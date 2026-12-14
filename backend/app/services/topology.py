"""Graph data for Cytoscape.js, built only from stored flows with real endpoints."""

from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.detection import policy
from app.models import DetectionEvent, DetectionFlow, Host, NetworkFlow
from app.services.alerts import severity_order

SAMPLE_FLOWS = 5


def _detection_pairs(context):
    """(flow id, severity rank) of every detection above info, linked directly or through a time window."""
    D, rank = DetectionEvent, severity_order(DetectionEvent.severity)
    chosen = [*context, D.severity != "info"]
    direct = select(D.flow_id.label("flow_id"), D.id.label("detection_id"), rank.label("rank")).where(D.flow_id.is_not(None), *chosen)
    linked = select(DetectionFlow.flow_id, D.id, rank).join(D, DetectionFlow.detection_id == D.id).where(*chosen)
    return direct.union(linked).subquery()


def graph(session: Session, capture_id=None, session_id=None, time_from=None, time_to=None, address: str | None = None, depth: int = 1,
          suspicious_only: bool = False, protocol: str | None = None, max_edges: int = 200) -> dict[str, Any]:
    """Edges with the most flows first. With an address, its neighbourhood is followed up to `depth` steps."""
    F, D = NetworkFlow, DetectionEvent
    if session_id:
        where, context = [F.session_id == session_id], [D.session_id == session_id]
    else:
        where, context = [F.capture_id == capture_id, F.session_id.is_(None)], [D.capture_id == capture_id, D.session_id.is_(None)]
    if time_from:
        where.append(F.started_at >= time_from)
    if time_to:
        where.append(F.started_at < time_to)
    if protocol:
        where.append(F.protocol == protocol.upper())
    found = _detection_pairs(context)
    if suspicious_only:
        where.append(F.id.in_(select(found.c.flow_id)))

    reached: set[str] | None = None
    if address:
        reached, frontier = {address}, {address}
        for _ in range(depth - 1):
            rows = session.execute(select(F.src_ip, F.dst_ip).distinct().where(*where, or_(F.src_ip.in_(frontier), F.dst_ip.in_(frontier))).limit(max_edges)).all()
            frontier = {str(ip) for row in rows for ip in row} - reached
            if not frontier:
                break
            reached |= frontier
        where.append(or_(F.src_ip.in_(reached), F.dst_ip.in_(reached)))

    total = session.scalar(select(func.count()).select_from(select(F.src_ip, F.dst_ip).distinct().where(*where).subquery()))
    count = func.count()
    edges = session.execute(
        select(F.src_ip, F.dst_ip, count.label("flows"), func.sum(F.wire_bytes).label("bytes"), func.sum(F.fwd_packets + F.bwd_packets).label("packets"),
               func.min(F.started_at).label("first"), func.max(F.ended_at).label("last"), func.array_agg(F.protocol.distinct()).label("protocols"),
               func.array_agg(F.id).label("ids"))
        .where(*where).group_by(F.src_ip, F.dst_ip).order_by(count.desc(), F.src_ip, F.dst_ip).limit(max_edges)).all()
    addresses = sorted({str(ip) for e in edges for ip in (e.src_ip, e.dst_ip)})
    pairs: dict[tuple, dict] = {}
    if edges:
        stmt = select(F.src_ip, F.dst_ip, func.count(found.c.detection_id.distinct()).label("detections"), func.count(F.id.distinct()).label("flows"),
                      func.max(found.c.rank).label("rank")).join(found, found.c.flow_id == F.id).where(*where, F.src_ip.in_(addresses)).group_by(F.src_ip, F.dst_ip)
        pairs = {(str(r.src_ip), str(r.dst_ip)): r for r in session.execute(stmt)}
    hosts = {}
    if edges:
        owner = Host.session_id == session_id if session_id else Host.capture_id == capture_id
        hosts = {str(h.ip): h for h in session.scalars(select(Host).where(owner, Host.ip.in_(addresses)))}

    nodes = {ip: {"id": ip, "label": ip, "host_id": None, "hostnames": [], "mac_addresses": [], "flows": 0, "wire_bytes": 0, "detections": 0,
                  "highest_severity": None} for ip in addresses}
    for ip, host in hosts.items():
        nodes[ip] |= {"host_id": host.id, "hostnames": [o.value for o in host.observations if o.kind == "hostname"][:5],
                      "mac_addresses": [o.value for o in host.observations if o.kind == "mac"][:5]}
    result = []
    for e in edges:
        src, dst = str(e.src_ip), str(e.dst_ip)
        detected = pairs.get((src, dst))
        severity = policy.ORDER[detected.rank] if detected else None
        for ip in {src, dst}:
            node = nodes[ip]
            node["flows"] += e.flows
            node["wire_bytes"] += int(e.bytes)
            node["detections"] += detected.detections if detected else 0
            node["highest_severity"] = policy.highest(*(s for s in (node["highest_severity"], severity) if s)) if severity else node["highest_severity"]
        result.append({"data": {
            "id": f"{src}->{dst}", "source": src, "target": dst, "flows": e.flows, "packets": int(e.packets), "wire_bytes": int(e.bytes),
            "protocols": sorted(e.protocols), "first_seen": e.first, "last_seen": e.last, "detections": detected.detections if detected else 0,
            "suspicious_flows": detected.flows if detected else 0, "highest_severity": severity, "sample_flow_ids": sorted(e.ids)[:SAMPLE_FLOWS],
        }})
    return {
        "elements": {"nodes": [{"data": n} for n in nodes.values()], "edges": result},
        "total_edges": total, "shown_edges": len(result), "truncated": total > len(result),
        "context": {"capture_id": capture_id, "session_id": session_id}, "centre": address, "depth": depth if address else None,
        "note": "Nodes are addresses observed in this capture or session. Node totals cover the shown edges only. The arrow points from the sender of the first packet.",
    }
