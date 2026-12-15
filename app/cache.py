"""분산 캐시 백엔드 — Upstash Redis 또는 프로세스 메모리. (Day090 시맨틱 캐시)

`UPSTASH_REDIS_URL`(또는 `REDIS_URL`)이 없으면 지금까지와 같은 메모리 캐시를 쓴다. URL이 있으면
rediss(TLS) 접속을 시도하고, 캐시는 원장이 아니므로 연결 실패 시 서비스를 멈추지 않고 메모리로 대체한다.
대체 상태는 `/health`·운영 콘솔의 `cache.backend`에 `degraded`로 표시한다.
"""
from __future__ import annotations

import json
import threading
import time
from urllib.parse import urlsplit


class CacheBackend:
    """JSON 값·작은 리스트를 넣는 최소 캐시 인터페이스. Redis가 죽어도 메모리로 읽기/쓰기가 계속된다."""

    def __init__(self, url: str = ""):
        self.url = url
        self.configured = bool(url)
        self.degraded = False
        self.error = ""
        self._lock = threading.Lock()
        self._mem: dict[str, tuple[str, float]] = {}
        self._redis = None
        self._retry_at = 0.0
        if url:
            try:
                import redis
                self._redis = redis.Redis.from_url(url, decode_responses=True, socket_connect_timeout=1.5, socket_timeout=1.5,
                                                   health_check_interval=30)
                self._redis.ping()
            except Exception as e:       # 캐시는 파생 상태라 서비스 중단 대신 메모리로 대체한다
                self.degraded = True
                self.error = type(e).__name__
                self._retry_at = time.time() + 30

    @property
    def redis_active(self) -> bool:
        if not self._redis or not self.degraded:
            return bool(self._redis)
        if time.time() < self._retry_at:
            return False
        try:
            self._redis.ping()
            self.degraded, self.error = False, ""
            return True
        except Exception:
            self._retry_at = time.time() + 30
            return False

    def _expire_memory(self) -> None:
        now = time.time()
        for key in [k for k, (_, exp) in self._mem.items() if exp and exp < now]:
            self._mem.pop(key, None)

    def _mem_get(self, key: str) -> str | None:
        with self._lock:
            self._expire_memory()
            item = self._mem.get(key)
            return item[0] if item else None

    def _mem_set(self, key: str, value: str, ttl: int = 0) -> None:
        with self._lock:
            self._mem[key] = (value, time.time() + ttl if ttl else 0.0)

    def _mem_delete_prefix(self, prefix: str) -> None:
        with self._lock:
            for key in [k for k in self._mem if k.startswith(prefix)]:
                self._mem.pop(key, None)

    def get_json(self, key: str, default=None):
        raw = None
        if self.redis_active:
            try:
                raw = self._redis.get(key)
            except Exception as e:
                self.degraded, self.error = True, type(e).__name__
        if raw is None:
            raw = self._mem_get(key)
        if raw is None:
            return default
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return default

    def set_json(self, key: str, value, ttl: int = 0) -> None:
        raw = json.dumps(value, ensure_ascii=False)
        written = False
        if self.redis_active:
            try:
                self._redis.set(key, raw, ex=ttl or None)
                written = True
            except Exception as e:
                self.degraded, self.error = True, type(e).__name__
        if not written:
            self._mem_set(key, raw, ttl)

    def get_list(self, key: str) -> list:
        if self.redis_active:
            try:
                out = []
                for raw in self._redis.lrange(key, 0, -1):
                    try:
                        out.append(json.loads(raw))
                    except (TypeError, json.JSONDecodeError):
                        pass
                return out
            except Exception as e:
                self.degraded, self.error = True, type(e).__name__
        raw = self._mem_get(key)
        if raw is None:
            return []
        try:
            rows = json.loads(raw)
            return rows if isinstance(rows, list) else []
        except json.JSONDecodeError:
            return []

    def set_list(self, key: str, rows: list, ttl: int = 0) -> None:
        if self.redis_active:
            try:
                pipe = self._redis.pipeline()
                pipe.delete(key)
                if rows:
                    pipe.rpush(key, *[json.dumps(x, ensure_ascii=False) for x in rows])
                if ttl:
                    pipe.expire(key, ttl)
                pipe.execute()
                return
            except Exception as e:
                self.degraded, self.error = True, type(e).__name__
        self._mem_set(key, json.dumps(rows, ensure_ascii=False), ttl)

    def append_list(self, key: str, item, ttl: int = 0, max_len: int = 20) -> None:
        raw = json.dumps(item, ensure_ascii=False)
        if self.redis_active:
            try:
                pipe = self._redis.pipeline()       # RPUSH+LTRIM은 원자적이라 여러 API 인스턴스가 함께 써도 최근 항목이 겹쳐 지워지지 않는다
                pipe.rpush(key, raw)
                pipe.ltrim(key, -max_len, -1)
                if ttl:
                    pipe.expire(key, ttl)
                pipe.execute()
                return
            except Exception as e:
                self.degraded, self.error = True, type(e).__name__
        rows = self.get_list(key)
        rows.append(item)
        self._mem_set(key, json.dumps(rows[-max_len:], ensure_ascii=False), ttl)

    def delete_prefix(self, prefix: str) -> None:
        self._mem_delete_prefix(prefix)
        if self.redis_active:
            try:
                for key in self._redis.scan_iter(prefix + "*", count=100):
                    self._redis.delete(key)
            except Exception as e:
                self.degraded, self.error = True, type(e).__name__

    def info(self) -> dict:
        out = {"configured": self.configured, "backend": "redis" if self.redis_active else "memory", "degraded": self.degraded}
        if self.degraded and self.configured:
            out["error"] = self.error
        if self.configured:
            u = urlsplit(self.url)
            out |= {"host": u.hostname or "", "port": u.port or 6379, "tls": u.scheme == "rediss"}
        return out


_BACKEND = None
_BACKEND_LOCK = threading.Lock()


def cache_backend() -> CacheBackend:
    """설정을 늦게 읽는 싱글턴. 테스트가 import 전에 환경을 비우면 메모리로 남는다."""
    global _BACKEND
    if _BACKEND is None:
        with _BACKEND_LOCK:
            if _BACKEND is None:
                from .config import settings
                _BACKEND = CacheBackend(settings.redis_url)
    return _BACKEND


def reset_cache_backend_for_tests() -> None:
    global _BACKEND
    with _BACKEND_LOCK:
        _BACKEND = None
