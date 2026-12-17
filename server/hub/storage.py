from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import re
import secrets
import time
from pathlib import Path
from typing import Any

from i18n import tr

USERNAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_\-]{1,23}$")
NODE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9\-]{0,31}$")


def validate_password_policy(password: str) -> bool:
    """Enforce >= 8 chars with at least one uppercase (A-Z) and one lowercase (a-z) letter."""
    pw = password or ""
    return (
        len(pw) >= 8
        and any("A" <= ch <= "Z" for ch in pw)
        and any("a" <= ch <= "z" for ch in pw)
    )


def hash_password(password: str, salt_hex: str | None = None) -> dict[str, str]:
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32)
    return {"salt": salt.hex(), "hash": dk.hex()}


def verify_password(password: str, pw_record: dict[str, str]) -> bool:
    if not pw_record or "salt" not in pw_record or "hash" not in pw_record:
        return False
    check = hash_password(password, pw_record["salt"])
    return hmac.compare_digest(check["hash"], pw_record["hash"])


async def hash_password_async(
    password: str,
    salt_hex: str | None = None,
    sem: asyncio.Semaphore | None = None,
) -> dict[str, str]:
    if sem is not None:
        async with sem:
            return await asyncio.to_thread(hash_password, password, salt_hex)
    return await asyncio.to_thread(hash_password, password, salt_hex)


async def verify_password_async(
    password: str,
    pw_record: dict[str, str],
    sem: asyncio.Semaphore | None = None,
) -> bool:
    if not pw_record or "salt" not in pw_record or "hash" not in pw_record:
        return False
    if sem is not None:
        async with sem:
            return await asyncio.to_thread(verify_password, password, pw_record)
    return await asyncio.to_thread(verify_password, password, pw_record)


def sha256_hex(secret: str) -> str:
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def mask_secret(secret: str, visible: int = 6) -> str:
    if not secret:
        return ""
    head = secret[:visible]
    return head + "•" * max(6, len(secret) - visible)


def format_bytes(num: int) -> str:
    n = float(max(0, num))
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{int(n)} B"
        n /= 1024
    return f"{n:.1f} TB"


def format_duration(seconds: int) -> str:
    s = max(0, int(seconds))
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    if h > 0:
        return f"{h}小时{m}分"
    if m > 0:
        return f"{m}分{sec}秒"
    return f"{sec}秒"


class HubStore:
    """Zero-plaintext-secret persistence: passwords use salted scrypt; join tokens & invite codes store SHA-256 only."""

    def __init__(self, data_dir: Path) -> None:
        self._dir = data_dir
        self._dir.mkdir(parents=True, exist_ok=True)
        self._users_path = self._dir / "users.json"
        self._invites_path = self._dir / "invites.json"
        self._nodes_path = self._dir / "nodes.json"
        self._lock = asyncio.Lock()
        self._pw_sem = asyncio.Semaphore(4)

        self._users: dict[str, dict[str, Any]] = self._load_json(self._users_path)
        self._invites: dict[str, dict[str, Any]] = self._load_json(self._invites_path)
        self._nodes: dict[str, dict[str, Any]] = self._load_json(self._nodes_path)
        self._dummy_pw_record: dict[str, str] = hash_password("LumiNoxe-Dummy-Timing-Guard")
        self._migrate_plaintext_secrets()

    @staticmethod
    def _load_json(path: Path) -> dict[str, Any]:
        bak = path.with_suffix(".json.bak")
        if path.exists():
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    return raw
            except Exception as primary_err:
                if bak.exists():
                    try:
                        raw_bak = json.loads(bak.read_text(encoding="utf-8"))
                        if isinstance(raw_bak, dict):
                            print(f"[storage] WARNING: {path.name} corrupted ({primary_err}); recovered from {bak.name}")
                            return raw_bak
                    except Exception:
                        pass
                # Refuse to silently return {} and overwrite an existing corrupted DB!
                if path.stat().st_size > 0:
                    raise RuntimeError(f"Corrupted Hub database file {path}: {primary_err}") from primary_err
        elif bak.exists():
            try:
                raw_bak = json.loads(bak.read_text(encoding="utf-8"))
                if isinstance(raw_bak, dict):
                    return raw_bak
            except Exception:
                pass
        return {}

    @staticmethod
    def _save_json(path: Path, data: dict[str, Any]) -> None:
        payload = json.dumps(data, ensure_ascii=False, indent=2)
        if path.exists():
            try:
                bak = path.with_suffix(".json.bak")
                bak_tmp = path.with_suffix(".json.bak.tmp")
                bak_tmp.write_bytes(path.read_bytes())
                bak_tmp.replace(bak)
            except Exception:
                pass
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(payload, encoding="utf-8")
        tmp.replace(path)

    def _migrate_plaintext_secrets(self) -> None:
        """Convert any legacy plaintext join_token or invite code entries to SHA-256 hashes seamlessly."""
        u_dirty = False
        for u in self._users.values():
            if "join_token" in u:
                raw = str(u.pop("join_token") or "")
                if raw and not u.get("join_token_hash"):
                    u["join_token_hash"] = sha256_hex(raw)
                    u["token_preview"] = mask_secret(raw, 6)
                u_dirty = True
        if u_dirty:
            self._save_json(self._users_path, self._users)

        i_dirty = False
        new_invites: dict[str, dict[str, Any]] = {}
        for k, inv in self._invites.items():
            if "code" in inv and "code_hash" not in inv:
                raw_code = str(inv.pop("code") or k).upper()
                inv_id = inv.get("id") or secrets.token_hex(6)
                inv["id"] = inv_id
                inv["code_hash"] = sha256_hex(raw_code)
                inv["code_preview"] = mask_secret(raw_code, 4)
                inv.setdefault("failed_attempts", 0)
                inv.setdefault("max_attempts", 5)
                inv.setdefault("invalidated_reason", "")
                new_invites[inv_id] = inv
                i_dirty = True
            else:
                inv_id = inv.get("id") or k
                inv["id"] = inv_id
                new_invites[inv_id] = inv
        if i_dirty:
            self._invites = new_invites
            self._save_json(self._invites_path, self._invites)

    def has_admin(self) -> bool:
        return any(u.get("role") == "admin" for u in self._users.values())

    def get_or_create_session_secret(self, env_secret: str = "") -> str:
        s = (env_secret or "").strip()
        if s:
            return s
        sec_path = self._dir / ".session_secret"
        if sec_path.exists():
            try:
                val = sec_path.read_text(encoding="utf-8").strip()
                if len(val) >= 32:
                    return val
            except Exception:
                pass
        val = secrets.token_hex(32)
        sec_path.write_text(val, encoding="utf-8")
        try:
            sec_path.chmod(0o600)
        except Exception:
            pass
        return val

    async def setup_initial_admin(
        self, username: str, password: str, ip: str = "", lang: str = "zh-CN"
    ) -> tuple[dict[str, Any] | None, str, dict[str, Any]]:
        """Create the very first admin account manually via /setup (one-time only)."""
        uname = (username or "").strip()
        if not USERNAME_RE.match(uname):
            return None, "", {
                "code": "INVALID_FORMAT",
                "status": 400,
                "message": tr(lang, "err_user_fmt"),
            }
        if not validate_password_policy(password):
            return None, "", {
                "code": "INVALID_FORMAT",
                "status": 400,
                "message": tr(lang, "err_pw_short"),
            }

        async with self._lock:
            if self.has_admin():
                return None, "", {
                    "code": "ALREADY_INITIALIZED",
                    "status": 403,
                    "message": tr(lang, "err_setup_already"),
                }
            if uname in self._users:
                return None, "", {
                    "code": "USERNAME_TAKEN",
                    "status": 409,
                    "message": "该用户名已存在，请更换其他管理员用户名。",
                }
            now_str = time.strftime("%Y-%m-%d %H:%M:%S")
            plain_token = secrets.token_hex(16)
            pw_hash = await hash_password_async(password, sem=self._pw_sem)
            user = {
                "username": uname,
                "role": "admin",
                "password": pw_hash,
                "join_token_hash": sha256_hex(plain_token),
                "token_preview": mask_secret(plain_token, 6),
                "disabled": False,
                "created_at": now_str,
                "last_ip": ip,
                "total_online_secs": 0,
                "total_bytes": 0,
                "invited_by": "setup",
            }
            self._users[uname] = user
            self._save_json(self._users_path, self._users)
            return dict(user), plain_token, {}

    def ensure_admin(self, username: str, password: str, initial_join_token: str = "") -> None:
        uname = (username or "").strip()
        if not uname or not password:
            return
        now_str = time.strftime("%Y-%m-%d %H:%M:%S")
        existing = self._users.get(uname)
        if existing:
            existing["role"] = "admin"
            existing["disabled"] = False
            if not verify_password(password, existing.get("password", {})):
                existing["password"] = hash_password(password)
            if not existing.get("join_token_hash"):
                raw = initial_join_token or secrets.token_hex(16)
                existing["join_token_hash"] = sha256_hex(raw)
                existing["token_preview"] = mask_secret(raw, 6)
        else:
            raw = initial_join_token or secrets.token_hex(16)
            self._users[uname] = {
                "username": uname,
                "role": "admin",
                "password": hash_password(password),
                "join_token_hash": sha256_hex(raw),
                "token_preview": mask_secret(raw, 6),
                "disabled": False,
                "created_at": now_str,
                "last_ip": "",
                "total_online_secs": 0,
                "total_bytes": 0,
                "invited_by": "system",
            }
        migrated = False
        for node in self._nodes.values():
            if not node.get("owner"):
                node["owner"] = uname
                migrated = True
        self._save_json(self._users_path, self._users)
        if migrated:
            self._save_json(self._nodes_path, self._nodes)

    # ---------------- Users ----------------
    def get_user(self, username: str) -> dict[str, Any] | None:
        u = self._users.get(username)
        return dict(u) if u else None

    def get_user_by_token(self, token: str) -> dict[str, Any] | None:
        if not token:
            return None
        cand_hash = sha256_hex(token)
        for u in self._users.values():
            if u.get("disabled"):
                continue
            stored = u.get("join_token_hash", "")
            if stored and hmac.compare_digest(stored, cand_hash):
                return dict(u)
        return None

    def authenticate_user(self, username: str, password: str) -> dict[str, Any] | None:
        u = self._users.get((username or "").strip())
        if not u or u.get("disabled"):
            # Spend equivalent scrypt work so unknown/disabled accounts do not leak via login latency.
            verify_password(password, self._dummy_pw_record)
            return None
        if verify_password(password, u.get("password", {})):
            return dict(u)
        return None

    async def authenticate_user_async(self, username: str, password: str) -> dict[str, Any] | None:
        uname = (username or "").strip()
        u = self._users.get(uname)
        if not u or u.get("disabled"):
            await verify_password_async(password, self._dummy_pw_record, sem=self._pw_sem)
            return None
        pw_rec = dict(u.get("password") or {})
        if not await verify_password_async(password, pw_rec, sem=self._pw_sem):
            return None
        cur = self._users.get(uname)
        if not cur or cur.get("disabled"):
            return None
        return dict(cur)

    def all_users(self) -> list[dict[str, Any]]:
        return [dict(u) for u in self._users.values()]

    def _find_invite_by_code(self, code_upper: str) -> dict[str, Any] | None:
        target = sha256_hex(code_upper)
        for inv in self._invites.values():
            h = inv.get("code_hash", "")
            if h and hmac.compare_digest(h, target):
                return inv
        return None

    async def register_with_invite(
        self, invite_code: str, username: str, password: str, ip: str = "", lang: str = "zh-CN"
    ) -> tuple[dict[str, Any] | None, str, dict[str, Any]]:
        """
        Atomically register a user using a one-time invite code (hashed lookup).
        Returns (user_dict_or_None, plaintext_join_token_shown_once, error_dict).
        """
        code = (invite_code or "").strip().upper()
        uname = (username or "").strip()
        if not code:
            return None, "", {"code": "INVITE_REQUIRED", "status": 400, "message": tr(lang, "err_inv_required")}
        if not USERNAME_RE.match(uname):
            return None, "", {
                "code": "INVALID_FORMAT",
                "status": 400,
                "message": tr(lang, "err_user_fmt"),
            }
        if not validate_password_policy(password):
            return None, "", {
                "code": "INVALID_FORMAT",
                "status": 400,
                "message": tr(lang, "err_pw_short"),
            }

        async with self._lock:
            inv = self._find_invite_by_code(code)
            if not inv:
                return None, "", {"code": "INVITE_NOT_FOUND", "status": 400, "message": tr(lang, "err_inv_not_found")}
            if inv.get("used"):
                return None, "", {"code": "INVITE_USED", "status": 400, "message": tr(lang, "err_inv_used")}

            max_att = int(inv.get("max_attempts", 5))
            cur_att = int(inv.get("failed_attempts", 0))
            if inv.get("revoked") or cur_att >= max_att:
                reason = inv.get("invalidated_reason") or "revoked"
                return None, "", {
                    "code": "INVITE_INVALIDATED",
                    "status": 403,
                    "attempts": cur_att,
                    "max_attempts": max_att,
                    "remaining": 0,
                    "message": tr(lang, "err_inv_invalidated", reason=reason),
                }

            if uname in self._users:
                cur_att += 1
                inv["failed_attempts"] = cur_att
                remaining = max(0, max_att - cur_att)
                if cur_att >= max_att:
                    inv["revoked"] = True
                    inv["invalidated_reason"] = f"5/{max_att} duplicate attempts"
                    self._save_json(self._invites_path, self._invites)
                    return None, "", {
                        "code": "INVITE_EXHAUSTED",
                        "status": 403,
                        "attempts": cur_att,
                        "max_attempts": max_att,
                        "remaining": 0,
                        "message": tr(lang, "err_inv_exhausted", uname=uname, max_att=max_att),
                    }
                self._save_json(self._invites_path, self._invites)
                return None, "", {
                    "code": "USERNAME_TAKEN",
                    "status": 409,
                    "attempts": cur_att,
                    "max_attempts": max_att,
                    "remaining": remaining,
                    "message": tr(lang, "err_inv_dup", att=cur_att, max_att=max_att, uname=uname, rem=remaining),
                }

            now_str = time.strftime("%Y-%m-%d %H:%M:%S")
            plain_token = secrets.token_hex(16)
            pw_hash = await hash_password_async(password, sem=self._pw_sem)
            user = {
                "username": uname,
                "role": "user",
                "password": pw_hash,
                "join_token_hash": sha256_hex(plain_token),
                "token_preview": mask_secret(plain_token, 6),
                "disabled": False,
                "created_at": now_str,
                "last_ip": ip,
                "total_online_secs": 0,
                "total_bytes": 0,
                "invited_by": inv.get("created_by", "admin"),
                "invite_preview": inv.get("code_preview", ""),
                "invite_note": inv.get("note", ""),
            }
            self._users[uname] = user
            inv["used"] = True
            inv["used_by"] = uname
            inv["used_at"] = now_str
            self._save_json(self._users_path, self._users)
            self._save_json(self._invites_path, self._invites)
            return dict(user), plain_token, {}

    async def reset_join_token(self, username: str) -> str | None:
        async with self._lock:
            u = self._users.get(username)
            if not u:
                return None
            new_tok = secrets.token_hex(16)
            u["join_token_hash"] = sha256_hex(new_tok)
            u["token_preview"] = mask_secret(new_tok, 6)
            self._save_json(self._users_path, self._users)
            return new_tok

    async def sync_user_password(self, username: str, new_password: str) -> tuple[bool, bool]:
        """
        Update user's portal login password (salted scrypt, zero plaintext) to match
        the verified client's local Sunshine password.
        Returns (changed, ok). Raises ValueError if password violates policy.
        """
        if not validate_password_policy(new_password):
            raise ValueError("password_policy_violation")
        async with self._lock:
            u = self._users.get(username)
            if not u or u.get("disabled"):
                return False, False
            pw_rec = dict(u.get("password") or {})
            if await verify_password_async(new_password, pw_rec, sem=self._pw_sem):
                return False, True
            u["password"] = await hash_password_async(new_password, sem=self._pw_sem)
            self._save_json(self._users_path, self._users)
            return True, True

    async def set_user_disabled(self, username: str, disabled: bool) -> bool:
        async with self._lock:
            u = self._users.get(username)
            if not u or u.get("role") == "admin":
                return False
            u["disabled"] = bool(disabled)
            if disabled:
                u["session_epoch"] = int(u.get("session_epoch") or 0) + 1
            self._save_json(self._users_path, self._users)
            return True

    async def delete_user(self, username: str) -> list[str]:
        async with self._lock:
            u = self._users.get(username)
            if not u or u.get("role") == "admin":
                return []
            del self._users[username]
            removed_nodes = [nid for nid, n in self._nodes.items() if n.get("owner") == username]
            for nid in removed_nodes:
                del self._nodes[nid]
            self._save_json(self._users_path, self._users)
            self._save_json(self._nodes_path, self._nodes)
            return removed_nodes

    async def record_user_activity(self, username: str, ip: str = "", add_secs: int = 0, add_bytes: int = 0) -> None:
        async with self._lock:
            u = self._users.get(username)
            if not u:
                return
            if ip:
                u["last_ip"] = ip
            if add_secs > 0:
                u["total_online_secs"] = int(u.get("total_online_secs", 0)) + int(add_secs)
            if add_bytes > 0:
                u["total_bytes"] = int(u.get("total_bytes", 0)) + int(add_bytes)
            self._save_json(self._users_path, self._users)

    # ---------------- One-Time Invites (Hashed at Rest) ----------------
    async def create_invite(self, created_by: str, note: str = "") -> dict[str, Any]:
        """Creates an invite storing only SHA-256 hash on disk; returns plaintext `code` once for immediate copy."""
        async with self._lock:
            inv_id = secrets.token_hex(6)
            plain_code = secrets.token_hex(6).upper()
            inv = {
                "id": inv_id,
                "code_hash": sha256_hex(plain_code),
                "code_preview": mask_secret(plain_code, 4),
                "note": (note or "").strip()[:40],
                "created_by": created_by,
                "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                "used": False,
                "used_by": "",
                "used_at": "",
                "revoked": False,
                "failed_attempts": 0,
                "max_attempts": 5,
                "invalidated_reason": "",
            }
            self._invites[inv_id] = inv
            self._save_json(self._invites_path, self._invites)
            out = dict(inv)
            out["code"] = plain_code  # Returned ONLY once at creation time!
            return out

    async def revoke_invite(self, invite_id: str) -> bool:
        """Delete an unused invite directly from storage so it disappears immediately from /admin."""
        async with self._lock:
            inv = self._invites.get(invite_id)
            if not inv or inv.get("used"):
                return False
            del self._invites[invite_id]
            self._save_json(self._invites_path, self._invites)
            return True

    def active_invites(self, limit: int = 10) -> tuple[list[dict[str, Any]], int]:
        """Return only unused, non-revoked invites (newest first), capped at `limit`, plus total active count."""
        invs = [
            dict(v)
            for v in self._invites.values()
            if not v.get("used")
            and not v.get("revoked")
            and int(v.get("failed_attempts", 0)) < int(v.get("max_attempts", 5))
        ]
        invs.sort(key=lambda x: x.get("created_at", ""), reverse=True)
        return invs[:limit], len(invs)

    def all_invites(self) -> list[dict[str, Any]]:
        invs = [dict(v) for v in self._invites.values()]
        invs.sort(key=lambda x: x.get("created_at", ""), reverse=True)
        return invs

    async def cleanup_caches(self, used_ttl_days: int = 30, revoked_ttl_hours: int = 24) -> dict[str, int]:
        """Remove orphan .tmp files and prune expired used/revoked invite records."""
        removed_tmp = 0
        for p in self._dir.glob("*.tmp"):
            try:
                p.unlink()
                removed_tmp += 1
            except Exception:
                pass

        now = time.time()
        removed_invites = 0
        async with self._lock:
            to_delete: list[str] = []
            for inv_id, inv in self._invites.items():
                is_used = bool(inv.get("used"))
                is_revoked = bool(inv.get("revoked")) or int(inv.get("failed_attempts", 0)) >= int(inv.get("max_attempts", 5))
                if not is_used and not is_revoked:
                    continue
                ts_str = inv.get("used_at") or inv.get("created_at") or ""
                try:
                    ts = time.mktime(time.strptime(ts_str, "%Y-%m-%d %H:%M:%S"))
                except Exception:
                    ts = 0.0
                age = max(0.0, now - ts)
                if is_revoked and age >= revoked_ttl_hours * 3600:
                    to_delete.append(inv_id)
                elif is_used and age >= used_ttl_days * 86400:
                    to_delete.append(inv_id)
            for inv_id in to_delete:
                del self._invites[inv_id]
                removed_invites += 1
            if removed_invites:
                self._save_json(self._invites_path, self._invites)
        return {"removed_tmp": removed_tmp, "removed_invites": removed_invites}

    # ---------------- Nodes (Strictly Owned per User) ----------------
    def _make_slug(self, preferred: str, owner: str, client_id: str) -> str:
        base = re.sub(r"[^a-z0-9\-]+", "-", (preferred or "").lower()).strip("-")[:20]
        if len(base) < 3 or not re.match(r"^[a-z0-9]", base):
            h = hashlib.sha1(f"{owner}:{client_id}".encode("utf-8")).hexdigest()[:6]
            base = f"pc-{h}"
        candidate = base
        idx = 2
        while candidate in self._nodes and not (
            self._nodes[candidate].get("owner") == owner and self._nodes[candidate].get("client_id") == client_id
        ):
            candidate = f"{base[:18]}-{idx}"
            idx += 1
        return candidate

    async def register_node(
        self, owner: str, client_id: str, display_name: str, preferred_id: str = "", ip: str = ""
    ) -> dict[str, Any]:
        async with self._lock:
            existing_id = None
            for nid, info in self._nodes.items():
                if info.get("owner") == owner and info.get("client_id") == client_id:
                    existing_id = nid
                    break

            now_str = time.strftime("%Y-%m-%d %H:%M:%S")
            if ip and owner in self._users:
                self._users[owner]["last_ip"] = ip
                self._save_json(self._users_path, self._users)

            if existing_id:
                node = self._nodes[existing_id]
                if display_name and not node.get("custom_name"):
                    node["display_name"] = display_name
                node["updated_at"] = now_str
                if ip:
                    node["last_ip"] = ip
                self._save_json(self._nodes_path, self._nodes)
                return dict(node)

            nid = self._make_slug(preferred_id or display_name, owner, client_id)
            node = {
                "node_id": nid,
                "owner": owner,
                "client_id": client_id,
                "display_name": display_name or nid,
                "url_prefix": f"/n/{nid}",
                "created_at": now_str,
                "updated_at": now_str,
                "last_ip": ip,
            }
            self._nodes[nid] = node
            self._save_json(self._nodes_path, self._nodes)
            return dict(node)

    def get_node(self, node_id: str) -> dict[str, Any] | None:
        n = self._nodes.get(node_id)
        return dict(n) if n else None

    def nodes_for_user(self, owner: str) -> list[dict[str, Any]]:
        return [dict(n) for n in self._nodes.values() if n.get("owner") == owner]

    def all_nodes(self) -> list[dict[str, Any]]:
        return [dict(n) for n in self._nodes.values()]

    async def rename_node_for_user(self, node_id: str, owner: str, display_name: str) -> dict[str, Any] | None:
        clean = (display_name or "").strip()[:48]
        if not clean:
            return None
        async with self._lock:
            n = self._nodes.get(node_id)
            if not n or n.get("owner") != owner:
                return None
            n["display_name"] = clean
            n["custom_name"] = True
            n["updated_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
            self._save_json(self._nodes_path, self._nodes)
            return dict(n)

    async def delete_node_for_user(self, node_id: str, owner: str) -> bool:
        async with self._lock:
            n = self._nodes.get(node_id)
            if not n or n.get("owner") != owner:
                return False
            del self._nodes[node_id]
            self._save_json(self._nodes_path, self._nodes)
            return True
