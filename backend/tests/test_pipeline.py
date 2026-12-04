import json
import os
import subprocess
from datetime import timedelta

import fakeredis
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from moto import mock_aws

os.environ.setdefault("DATABASE_URL", "sqlite://")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/0")
os.environ.setdefault("S3_BUCKET", "clipflow-test")
os.environ.setdefault("APP_SECRET", "test-secret-not-used-in-any-deployment")
os.environ.setdefault("ADMIN_PASSWORD", "test-password")
os.environ.setdefault("COOKIE_SECURE", "false")

from backend.clipflow import main, security
from backend.clipflow.db import Job, Session, engine, now
from backend.clipflow.sources import identify
from backend.clipflow.storage import storage
from sqlalchemy.pool import StaticPool
from workers import tasks
from workers.media import dimensions
from workers.story_topics import Story

# Tests use an in-memory database shared by ASGI and the worker test thread.
from sqlalchemy import create_engine


@pytest.fixture
def client(monkeypatch):
    database = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    monkeypatch.setattr("backend.clipflow.db.engine", database)
    Session.configure(bind=database)
    command.upgrade(Config("backend/alembic.ini"), "head")
    server = fakeredis.FakeServer()
    monkeypatch.setattr(security.Redis, "from_url", lambda *_, **__: fakeredis.FakeRedis(server=server))
    with mock_aws(), TestClient(main.app) as client:
        storage.cache_clear()
        storage().create_bucket(Bucket=main.cfg.s3_bucket)
        yield client
        storage.cache_clear()
    database.dispose()
    Session.configure(bind=engine)


@pytest.fixture(scope="module")
def source(tmp_path_factory):
    path = tmp_path_factory.mktemp("media") / "source.mp4"
    subprocess.run([
        "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=15",
        "-f", "lavfi", "-i", "sine=frequency=440", "-t", "18", "-c:v", "libx264", "-c:a", "aac", str(path),
    ], check=True, timeout=30)
    return path.read_bytes()


action = {"X-ClipFlow-Action": "1"}
upload_headers = {**action, "Content-Type": "video/mp4"}
upload_path = "/api/jobs?title=Prueba&authorized=true&start=2&duration=15&aspect=9:16&resolution=720"


def sign_in(client):
    response = client.post("/api/login", headers=action, json={"password": "test-password"})
    assert response.status_code == 200
    assert "HttpOnly" in response.headers["set-cookie"]


@pytest.fixture(scope="module")
def highlight_source(tmp_path_factory):
    path = tmp_path_factory.mktemp("media") / "moments.mp4"
    subprocess.run([
        "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=black:size=320x180:rate=15",
        "-f", "lavfi", "-i", "sine=frequency=440", "-af",
        "volume='if(between(t,5,11)+between(t,31,37),4,0)':eval=frame",
        "-t", "50", "-c:v", "libx264", "-c:a", "aac", str(path),
    ], check=True, timeout=30)
    return path.read_bytes()


def test_automatic_batch_selects_two_distinct_moments_and_streams(client, monkeypatch, highlight_source):
    sign_in(client)
    monkeypatch.setattr(main.celery, "send_task", lambda *args, **kwargs: None)
    monkeypatch.setattr(main.cfg, "serve_media_through_api", True)
    response = client.post(upload_path + "&mode=automatic&max_clips=3&min_score=55&template=center",
                           content=highlight_source, headers=upload_headers)
    assert response.status_code == 202, response.text
    job_path = "/api/jobs/" + response.json()["id"]
    tasks.render(response.json()["id"])
    job = client.get(job_path).json()
    assert job["status"] == "ready", job
    assert len(job["clips"]) == 2
    starts = sorted(clip["start"] for clip in job["clips"])
    assert starts[0] <= 8 < starts[0] + 15
    assert starts[1] <= 34 < starts[1] + 15
    assert starts[0] + 15 <= starts[1]
    assert all(55 <= clip["score"] <= 100 for clip in job["clips"])
    assert client.get("/api/stats").json()["generated"] == 2
    url = client.get(job_path + "/media?clip=2&download=true").json()["url"]
    result = client.get(url, headers={"Range": "bytes=0-63"})
    assert result.status_code == 206
    assert result.headers["content-range"].startswith("bytes 0-63/")
    assert result.headers["content-disposition"].startswith("attachment;")
    assert result.content[4:8] == b"ftyp"
    assert client.get(job_path + "/media?clip=3").status_code == 404
    client.post("/api/logout", headers=action)
    assert client.get(url).status_code == 401


def test_automatic_batch_respects_threshold(client, monkeypatch, highlight_source):
    sign_in(client)
    monkeypatch.setattr(main.celery, "send_task", lambda *args, **kwargs: None)
    response = client.post(upload_path + "&mode=automatic&max_clips=3&min_score=100",
                           content=highlight_source, headers=upload_headers)
    assert response.status_code == 202, response.text
    id = response.json()["id"]
    tasks.render(id)
    job = client.get("/api/jobs/" + id).json()
    assert job["status"] == "no_matches", job
    assert job["clips"] == []
    assert job["output_bytes"] == 0
    assert client.get("/api/stats").json()["generated"] == 0


def test_daily_story_queues_once_and_has_playable_media(client, monkeypatch):
    queued = []
    monkeypatch.setattr(main.cfg, "stories_enabled", True)
    monkeypatch.setattr(main.cfg, "serve_media_through_api", True)
    monkeypatch.setattr(main.celery, "send_task", lambda name, args: queued.append((name, args)))
    story = Story("Una historia nueva", ("Primer momento.", "Segundo momento."), "https://es.wikipedia.org/?curid=123")
    monkeypatch.setattr(tasks, "choose_story", lambda day, titles: story)

    def generate(chosen, folder, target, voice, threads):
        assert chosen == story
        target.write_bytes(b"\0\0\0\x20ftyp")
        return 30

    monkeypatch.setattr(tasks, "generate_story_video", generate)
    path = "/api/stories/today"
    assert client.post(path, headers=action).status_code == 401
    sign_in(client)
    first = client.post(path, headers=action)
    assert first.status_code == 202
    id = first.json()["id"]
    assert client.post(path, headers=action).json()["id"] == id
    assert queued == [("clipflow.render", [id])]
    tasks.render(id)
    finished = client.post(path, headers=action).json()
    assert (finished["title"], finished["status"], finished["duration"]) == (story.title, "ready", 30)
    assert finished["story_source"] == story.source
    assert client.get("/api/jobs").json() == []
    file_url = client.get(f"/api/jobs/{id}/media").json()["url"]
    assert client.get(file_url).content.endswith(b"ftyp")


def test_story_falls_back_to_an_original(monkeypatch):
    from workers import story_topics

    monkeypatch.setattr(story_topics, "wikipedia_story", lambda query, recent_titles: None)
    first = story_topics.choose_story("2026-12-04", set())
    second = story_topics.choose_story("2026-12-04", {first.title})
    assert first.source is None
    assert second.title != first.title
    assert all(len(line) <= 96 for line in second.lines)


@pytest.mark.parametrize("url,platform", [
    ("https://youtu.be/abcdefghijk", "YouTube"),
    ("https://www.youtube.com/live/abcdefghijk", "YouTube"),
    ("https://twitch.tv/videos/123", "Twitch"),
    ("https://kick.com/example", "Kick"),
    ("https://www.tiktok.com/@example/live", "TikTok Live"),
    ("https://www.facebook.com/watch/?v=123", "Facebook"),
    ("https://cdn.example.org/sample.mp4", "Video grabado"),
])
def test_classification(url, platform):
    result = identify(url)
    assert result["platform"] == platform
    assert result["import_available"] is False


@pytest.mark.parametrize("url", [
    "https://www.youtube.com/watch?v=abcdefghijk",
    "https://youtu.be/abcdefghijk?si=shared",
    "https://www.youtube.com/live/abcdefghijk",
    "https://www.youtube.com/shorts/abcdefghijk",
])
def test_youtube_playback_from_video_link(client, url):
    sign_in(client)
    response = client.post("/api/sources/check", headers=action, json={"url": url})
    assert response.status_code == 200
    assert response.json()["video_id"] == "abcdefghijk"
    assert response.json()["import_available"] is False
    assert "MP4" not in response.json()["message"]


def test_youtube_channel_requires_a_specific_video():
    source = identify("https://www.youtube.com/@canal-prueba/live")
    assert source["video_id"] is None
    assert "directo específico" in source["message"]


@pytest.mark.parametrize("url", [
    "http://www.youtube.com/watch?v=abcdefghijk",
    "https://www.youtube.com.evil.test/watch?v=abcdefghijk",
    "https://www.youtube.com:444/watch?v=abcdefghijk",
    "https://user@www.youtube.com/watch?v=abcdefghijk",
    "https://youtu.be/tooshort",
])
def test_invalid_sources(url):
    with pytest.raises(ValueError):
        identify(url)


def test_session_and_invalid_upload(client):
    assert client.get("/healthz").status_code == 200
    assert client.get("/api/jobs").status_code == 401
    assert client.post("/api/login", json={"password": "test-password"}).status_code == 403
    assert client.post("/api/login", headers=action, json={"password": "incorrect"}).status_code == 401
    sign_in(client)
    assert client.post(upload_path, content=b"invalid", headers=upload_headers).status_code == 422
    assert client.post(upload_path.replace("authorized=true", "authorized=false"),
                       content=b"invalid", headers=upload_headers).status_code == 422
    assert client.get("/api/stats").json()["failed"] == 1
    client.post("/api/logout", headers=action)
    assert client.get("/api/jobs").status_code == 401


@pytest.mark.parametrize("template", ["original", "center"])
def test_upload_worker_and_retention(client, monkeypatch, source, tmp_path, template):
    sign_in(client)
    messages = []
    monkeypatch.setattr(main.celery, "send_task", lambda name, args: messages.append((name, args)))
    response = client.post(upload_path + f"&template={template}", content=source, headers=upload_headers)
    assert response.status_code == 202, response.text
    job = response.json()
    assert job["status"] == "queued"
    assert messages == [("clipflow.render", [job["id"]])]

    tasks.cleanup()
    assert client.get("/api/stats").json()["storage_bytes"] == len(source)
    tasks.render(job["id"])
    tasks.render(job["id"])
    job_path = "/api/jobs/" + job["id"]
    ready = client.get(job_path).json()
    assert ready["status"] == "ready", ready
    assert ready["input_bytes"] == 0
    assert ready["output_bytes"] > 0
    assert client.get("/api/stats").json()["generated"] == 1
    assert client.get(job_path + "/media?download=true").status_code == 200

    path = tmp_path / "result.mp4"
    storage().download_file(main.cfg.s3_bucket, f'clips/{job["id"]}.mp4', str(path))
    result = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format",
                             "-of", "json", str(path)], check=True, capture_output=True, timeout=10)
    media = json.loads(result.stdout)
    video, audio = media["streams"]
    assert (video["codec_name"], video["width"], video["height"]) == ("h264", 720, 1280)
    assert audio["codec_name"] == "aac"
    assert float(media["format"]["duration"]) == pytest.approx(15, abs=.1)
    assert dimensions("9:16", 1080) == (1080, 1920)

    with Session.begin() as db:
        db.get(Job, job["id"]).finished_at = now() - timedelta(hours=main.cfg.retention_hours + 1)
    tasks.cleanup()
    assert client.get(job_path + "/media").status_code == 404
    assert client.get(job_path).json()["deleted_at"]
    assert client.get("/api/stats").json()["storage_bytes"] == 0
