"""Capture uploads, replay, the flow inspector, WebSocket updates and live monitoring."""

import queue
import threading
import time
import uuid

import pytest
from conftest import wait_job
from fixtures import CLIENT, SERVER, example_packets, packet, write_capture
from starlette.websockets import WebSocketDisconnect
from test_ml_api import ML, registered, run, split, train  # noqa: F401  (split is a fixture)

from app.core.errors import AppError
from app.database.session import session_scope
from app.models import MonitoringSession
from app.network import capture as live
from app.network.packets import RawPacket
from app.services import monitoring


def upload(client, path, filename=None):
    return client.post("/api/v1/captures", files={"file": (filename or path.name, path.read_bytes())})


def analysed(client, path) -> dict:
    response = upload(client, path)
    assert response.status_code == 202, response.text
    job = wait_job(client, response.json()["job"]["id"])
    assert job["status"] == "completed", job
    return client.get(f"/api/v1/captures/{response.json()['capture']['id']}").json()


@pytest.fixture(scope="module")
def without_model(client, tmp_path_factory):
    """Analysed before any capture model exists in this database."""
    path = tmp_path_factory.mktemp("captures") / "example.pcap"
    write_capture(path, example_packets())
    return analysed(client, path)


@pytest.fixture(scope="module")
def capture_models(client, without_model, split):  # noqa: F811
    model_id = train(client, split, feature_set="capture")["model_version_id"]
    detector = run(client, "/api/v1/anomalies/detectors",
                   {"algorithm": "isolation_forest", "split_id": split, "reference_rows": 300, "feature_set": "capture", "n_estimators": 20})
    for identifier, slot in ((model_id, "capture-classifier"), (detector["model_version_id"], "capture-anomaly")):
        registered(client, identifier)
        assert client.post(f"{ML}/models/{identifier}/activate").json()["slot"] == slot
    return client.get(f"{ML}/models/{model_id}").json()


def flows(client, **params):
    return client.get("/api/v1/flows", params={"page_size": 100, "order": "asc", **params}).json()["items"]


def test_capture_analysis_without_a_model_makes_no_predictions(client, without_model):
    details = without_model["details"]
    assert (without_model["packet_count"], without_model["flow_count"]) == (13, 4)
    assert details["transport_protocols"] == {"TCP": 8, "UDP": 3, "ICMP": 2} and details["link_types"] == ["Ethernet"]
    assert details["flows"]["scored"] == 0 and details["predictions"] is None and not details["file_truncated"]
    tcp = next(f for f in flows(client, capture_id=without_model["id"]) if f["protocol"] == "TCP")
    inspected = client.get(f"/api/v1/flows/{tcp['id']}").json()
    assert inspected["prediction"] is None and inspected["unavailable"]["prediction"] == "no_compatible_model_was_active"
    assert inspected["observations"]["tcp_flags"]["SYN"] == 2 and inspected["features"]["Flow Duration"] == 400_000


def test_flow_filters(client, without_model):
    identifier = without_model["id"]
    assert len(flows(client, capture_id=identifier, address=CLIENT)) == 4
    assert len(flows(client, capture_id=identifier, protocol="udp")) == 2
    assert len(flows(client, capture_id=identifier, port=80)) == 1
    assert client.get("/api/v1/flows", params={"address": "1.2.3"}).status_code == 422


def test_packet_inspection(client, without_model):
    page = client.get(f"/api/v1/captures/{without_model['id']}/packets", params={"offset": 3, "limit": 2}).json()
    assert [p["number"] for p in page["packets"]] == [4, 5]
    layers = page["packets"][0]["layers"]
    assert [layer["name"] for layer in layers] == ["Ethernet", "IP", "TCP", "Payload"] and layers[3]["fields"] == {"bytes": 100}


def test_capture_model_uses_only_confirmed_features(capture_models):
    assert len(capture_models["preprocessing"]["features"]) == 36
    assert capture_models["preprocessing"]["padding_harmonised"] is True


def test_replay_scores_complete_flows_and_is_reproducible(client, without_model, capture_models):
    sessions = []
    for _ in range(2):
        started = client.post("/api/v1/monitoring/replays", json={"capture_id": without_model["id"]}).json()
        assert wait_job(client, started["job_id"])["status"] == "completed"
        sessions.append(client.get(f"/api/v1/monitoring/sessions/{started['id']}").json())
    first, second = sessions
    assert (first["kind"], first["status"]) == ("replay", "completed")
    assert first["statistics"]["flows_sha256"] == second["statistics"]["flows_sha256"] == without_model["details"]["flows_sha256"]
    assert first["statistics"]["flows"]["not_scored"] == {"single_packet": 1, "protocol_not_in_training_data": 1}
    predictions = []
    for item in sessions:
        tcp = next(f for f in flows(client, session_id=item["id"]) if f["protocol"] == "TCP")
        inspected = client.get(f"/api/v1/flows/{tcp['id']}").json()
        assert inspected["model"]["id"] == capture_models["id"] and inspected["anomaly"]["threshold"]
        assert inspected["source_capture"]["id"] == without_model["id"] and "could not be tested" in inspected["prediction_basis"]
        assert tcp["started_at"].startswith("2023-11-14T22:13:20")  # Capture time, not replay time.
        predictions.append(inspected["prediction"]["probabilities"])
    assert predictions[0] == predictions[1]
    # The original analysis is untouched by replays.
    assert len(flows(client, capture_id=without_model["id"])) == 4


def test_replay_can_keep_the_original_timing(client, without_model):
    started = client.post("/api/v1/monitoring/replays", json={"capture_id": without_model["id"], "speed": 2}).json()
    begin = time.monotonic()
    job = wait_job(client, started["job_id"])
    assert job["status"] == "completed" and time.monotonic() - begin > 1.4  # 3.1 s of traffic at double speed


def test_websocket_reports_a_session(client, without_model, capture_models):
    started = client.post("/api/v1/monitoring/replays", json={"capture_id": without_model["id"]}).json()
    received = []
    with client.websocket_connect(f"/api/v1/monitoring/sessions/{started['id']}/updates", headers={"host": "127.0.0.1"}) as socket:
        while not received or received[-1]["session"]["status"] != "completed":
            received.append(socket.receive_json())
    identifiers = [f["id"] for message in received for f in message["completed_flows"]]
    assert len(identifiers) == len(set(identifiers)) == 4
    scored = [f for message in received for f in message["completed_flows"] if f["prediction"]]
    assert len(scored) == 2 and all(f["anomaly"] for f in scored)


def test_websocket_refuses_other_websites_and_unknown_sessions(client):
    url = f"/api/v1/monitoring/sessions/{uuid.uuid4()}/updates"
    with pytest.raises(WebSocketDisconnect) as error, client.websocket_connect(url, headers={"host": "127.0.0.1", "origin": "http://evil.example"}):
        pass
    assert error.value.code == 1008
    with client.websocket_connect(url, headers={"host": "127.0.0.1"}) as socket, pytest.raises(WebSocketDisconnect) as error:
        socket.receive_json()
    assert error.value.code == 4404


def test_bad_captures(client, tmp_path):
    text = tmp_path / "text.pcap"
    text.write_text("this is definitely not a packet capture")
    assert upload(client, text).json()["error"]["code"] == "invalid_capture"
    assert upload(client, text, "x.exe").json()["error"]["code"] == "unsupported_format"
    damaged = tmp_path / "damaged.pcap"
    write_capture(damaged, example_packets())
    damaged.write_bytes(damaged.read_bytes()[:-30])
    result = analysed(client, damaged)
    assert result["details"]["file_truncated"] is True and result["flow_count"] >= 3
    assert upload(client, damaged).json()["error"]["code"] == "duplicate_file"


def test_deleting_a_capture_removes_its_flows_and_replays(client, tmp_path):
    path = tmp_path / "delete.pcap"
    write_capture(path, example_packets()[:5])
    capture = analysed(client, path)
    started = client.post("/api/v1/monitoring/replays", json={"capture_id": capture["id"]}).json()
    wait_job(client, started["job_id"])
    assert client.delete(f"/api/v1/captures/{capture['id']}").status_code == 204
    assert client.get(f"/api/v1/monitoring/sessions/{started['id']}").status_code == 404
    assert flows(client, capture_id=capture["id"]) == []


def test_compatibility_matrix(client, split):  # noqa: F811
    result = client.get("/api/v1/captures/feature-compatibility").json()
    assert len(result["features"]) == 52 and sum(f["in_capture_model"] for f in result["features"]) == 36
    assert all(f["definition"] and f["direction"] for f in result["features"])


class FakeSource:
    """TEST FIXTURE: hands generated packets to the live pipeline in place of a network interface."""

    def __init__(self, frames, limit=1000, fail=False):
        self.queue, self.dropped, self.frames, self.fail, self.stopped = queue.Queue(limit), 0, frames, fail, False

    def start(self):
        for frame in self.frames:
            live.LiveSource.put(self, RawPacket(int(frame.time * 1e6), bytes(frame), 1, len(frame)))

    def check(self):
        if self.fail:
            raise AppError("capture_failed", "The capture stopped: the interface closed", 503)

    def stop(self):
        self.stopped = True


def wait_until(condition, timeout=20):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if value := condition():
            return value
        time.sleep(0.1)
    raise AssertionError("Condition was not reached in time")


def start_live(source, seconds=60):
    with session_scope() as session:
        return monitoring.manager.start(session, "test interface", 120, seconds, source).id


def read(client, identifier):
    return client.get(f"/api/v1/monitoring/sessions/{identifier}").json()


def test_live_pipeline_scores_finished_flows_only(client, capture_models):
    now = time.time()
    finished = [packet(now - 1 + i / 10, CLIENT, SERVER, 1000, 80, 50, "FA" if i == 4 else "A") for i in range(5)]
    unfinished = [packet(now - 1 + i / 10, CLIENT, SERVER, 2000, 80, 50) for i in range(5)]
    source = FakeSource(finished + unfinished)
    identifier = start_live(source)
    wait_until(lambda: read(client, identifier)["statistics"].get("flows", {}).get("stored") == 1)
    with session_scope() as session, pytest.raises(AppError) as error:
        monitoring.manager.start(session, "second", 120, 60, FakeSource([]))
    assert error.value.code == "already_monitoring"
    provisional = client.get(f"/api/v1/monitoring/sessions/{identifier}/provisional-flows").json()["flows"]
    assert [(f["src_port"], f["provisional"]) for f in provisional] == [(2000, True)]

    stopped = client.post(f"/api/v1/monitoring/live/{identifier}/stop").json()
    assert stopped["status"] == "stopped" and source.stopped
    result = {f["src_port"]: f for f in flows(client, session_id=identifier)}
    assert (result[1000]["complete"], result[1000]["not_scored_reason"]) == (True, None)
    assert (result[2000]["complete"], result[2000]["not_scored_reason"]) == (False, "incomplete_flow")
    assert client.get(f"/api/v1/flows/{result[1000]['id']}").json()["prediction"]
    assert client.get(f"/api/v1/flows/{result[2000]['id']}").json()["prediction"] is None
    assert client.post(f"/api/v1/monitoring/live/{identifier}/stop").status_code == 409


def test_live_queue_is_bounded_and_failures_are_recorded(client):
    frames = [packet(time.time(), CLIENT, SERVER, 1, 2)] * 50
    identifier = start_live(FakeSource(frames, limit=10, fail=True))
    result = wait_until(lambda: (r := read(client, identifier))["status"] == "failed" and r)
    assert result["statistics"]["dropped_packets"] == 40 and "interface closed" in result["error_message"]


def test_live_time_limit(client):
    identifier = start_live(FakeSource([]), seconds=1)
    assert wait_until(lambda: (r := read(client, identifier))["status"] != "running" and r)["status"] == "completed"


def test_abandoned_sessions_are_closed(client):
    with session_scope() as session:
        record = MonitoringSession(kind="live", status="running", interface="x", settings={"api_pid": 2**22 + 1})
        session.add(record)
        session.flush()
        identifier = record.id
    monitoring.close_abandoned()
    assert read(client, identifier)["status"] == "failed"


def test_live_capture_reports_availability_truthfully(client):
    state = client.get("/api/v1/monitoring/availability").json()
    assert client.get("/api/v1/monitoring/interfaces").json()
    assert state["available"] is not bool(state["problems"])
    if not state["available"]:
        response = client.post("/api/v1/monitoring/live", json={"interface": "Wi-Fi", "authorised": True})
        assert (response.status_code, response.json()["error"]["code"]) == (503, "capture_unavailable")
    refused = client.post("/api/v1/monitoring/live", json={"interface": "Wi-Fi", "authorised": False})
    assert refused.status_code == 422
    assert threading.active_count() < 50
