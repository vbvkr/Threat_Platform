"""The passive host inventory. A host is an address within one capture or one live session."""

from collections import Counter
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.errors import NotFound
from app.models import Alert, AlertGroup, CaseLink, DetectionEvent, Host, HostObservation, NetworkFlow
from app.services.flow_time import to_datetime


def get_host(session: Session, host_id: int) -> Host:
    host = session.get(Host, host_id)
    if host is None:
        raise NotFound("Host", host_id)
    return host


def _context(capture_id, session_id) -> dict[str, Any]:
    return {"capture_id": None, "session_id": session_id} if session_id else {"capture_id": capture_id, "session_id": None}


def update_hosts(session: Session, capture_id, session_id, flows: list[NetworkFlow], identities: dict) -> None:
    """Add newly stored flows and identities to the inventory of one context."""
    seen: dict[str, dict] = {}

    def entry(ip: str, first, last) -> dict:
        host = seen.setdefault(ip, {"first": first, "last": last, "source": 0, "destination": 0, "bytes": 0, "protocols": Counter()})
        host["first"], host["last"] = min(host["first"], first), max(host["last"], last)
        return host

    for flow in flows:
        source = entry(flow.src_ip, flow.started_at, flow.ended_at)
        source["source"] += 1
        destination = entry(flow.dst_ip, flow.started_at, flow.ended_at)
        destination["destination"] += 1
        for host in ((source, destination) if source is not destination else (source,)):
            host["bytes"] += flow.wire_bytes
            host["protocols"][flow.protocol] += 1
    for (ip, *_), o in identities.items():
        entry(ip, to_datetime(o.first), to_datetime(o.last))
    if not seen:
        return
    context = _context(capture_id, session_id)
    condition = [Host.capture_id.is_not_distinct_from(context["capture_id"]), Host.session_id.is_not_distinct_from(context["session_id"])]
    addresses = sorted(seen)
    known: dict[str, Host] = {}
    for start in range(0, len(addresses), 5000):
        known |= {str(h.ip): h for h in session.scalars(select(Host).where(*condition, Host.ip.in_(addresses[start : start + 5000])))}
    for ip in addresses:
        values = seen[ip]
        host = known.get(ip)
        if host is None:
            host = known[ip] = Host(ip=ip, first_seen=values["first"], last_seen=values["last"], flows_as_source=0, flows_as_destination=0,
                                    wire_bytes=0, protocols={}, **context)
            session.add(host)
        host.first_seen, host.last_seen = min(host.first_seen, values["first"]), max(host.last_seen, values["last"])
        host.flows_as_source += values["source"]
        host.flows_as_destination += values["destination"]
        host.wire_bytes += values["bytes"]
        host.protocols = dict(Counter(host.protocols) + values["protocols"])
    session.flush()
    rows = [{"host_id": known[ip].id, "kind": kind, "value": value, "source": source, "first_seen": to_datetime(o.first),
             "last_seen": to_datetime(o.last), "count": o.count} for (ip, kind, value, source), o in identities.items()]
    statement = insert(HostObservation)
    O, new = HostObservation, statement.excluded
    statement = statement.on_conflict_do_update(index_elements=["host_id", "kind", "value", "source"], set_={
        "first_seen": func.least(O.first_seen, new.first_seen), "last_seen": func.greatest(O.last_seen, new.last_seen), "count": O.count + new.count})
    for start in range(0, len(rows), 500):
        session.execute(statement, rows[start : start + 500])


def clear_hosts(session: Session, capture_id, session_id) -> None:
    context = _context(capture_id, session_id)
    session.query(Host).filter(Host.capture_id.is_not_distinct_from(context["capture_id"]),
                               Host.session_id.is_not_distinct_from(context["session_id"])).delete()


def flows_of(host: Host):
    F = NetworkFlow
    source = F.session_id == host.session_id if host.session_id else (F.capture_id == host.capture_id) & F.session_id.is_(None)
    return select(F).where(source, or_(F.src_ip == host.ip, F.dst_ip == host.ip))


def detections_of(host: Host):
    D = DetectionEvent
    source = D.session_id == host.session_id if host.session_id else (D.capture_id == host.capture_id) & D.session_id.is_(None)
    return select(D).where(source, or_(D.src_ip == host.ip, D.dst_ip == host.ip))


def describe(session: Session, host: Host) -> dict[str, Any]:
    """The inventory entry with related records. Shared MAC addresses are pointed out instead of interpreted."""
    detections = detections_of(host).subquery()
    by_source = session.execute(select(detections.c.source, func.count()).group_by(detections.c.source)).all()
    alerts = session.execute(select(Alert.status, func.count()).where(Alert.detection_id.in_(select(detections.c.id))).group_by(Alert.status)).all()
    macs = [o.value for o in host.observations if o.kind == "mac"]
    same = Host.capture_id.is_not_distinct_from(host.capture_id) & Host.session_id.is_not_distinct_from(host.session_id)
    shared = dict(session.execute(
        select(HostObservation.value, func.count(Host.ip.distinct())).join(Host, HostObservation.host_id == Host.id)
        .where(same, HostObservation.kind == "mac", HostObservation.value.in_(macs)).group_by(HostObservation.value)).all()) if macs else {}
    flows = flows_of(host).subquery()
    ports = session.execute(select(flows.c.protocol, flows.c.dst_port, func.count().label("n")).where(flows.c.dst_ip == host.ip, flows.c.dst_port.is_not(None), flows.c.bwd_packets > 0)
                            .group_by(flows.c.protocol, flows.c.dst_port).order_by(func.count().desc()).limit(20)).all()
    elsewhere = session.scalars(select(Host).where(Host.ip == host.ip, Host.id != host.id).order_by(Host.last_seen.desc()).limit(20)).all()
    return {
        "detections_by_source": dict(map(tuple, by_source)), "alerts_by_status": dict(map(tuple, alerts)),
        "addresses_sharing_mac": shared,
        "mac_note": "A MAC address shared by several addresses usually belongs to a router, not to this host." if any(v > 1 for v in shared.values()) else None,
        "answered_ports": [{"protocol": p, "port": port, "flows": n} for p, port, n in ports],
        "answered_ports_note": "Ports on which this address sent packets back. The services behind them are not identified.",
        "same_address_in_other_contexts": [{"host_id": h.id, "capture_id": h.capture_id, "session_id": h.session_id, "last_seen": h.last_seen} for h in elsewhere],
        "case_ids": list(session.scalars(select(CaseLink.case_id).where(CaseLink.host_id == host.id))),
        "alert_groups": session.scalar(select(func.count()).select_from(AlertGroup).where(
            AlertGroup.capture_id.is_not_distinct_from(host.capture_id), AlertGroup.session_id.is_not_distinct_from(host.session_id),
            or_(AlertGroup.src_ip == host.ip, AlertGroup.dst_ip == host.ip))),
    }
