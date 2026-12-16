from __future__ import annotations

from typing import Callable

import requests
import urllib3

from .config_store import AssignedBundle, ClientConfig, evaluate_password_strength
from .i18n import active_lang, tr

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


def register_with_hub(
    cfg: ClientConfig,
    log: Callable[[str], None],
    sync_password: bool = True,
) -> AssignedBundle:
    """
    Verify personal join_token with LumiNoxe-Server Hub, fetch node_id, url_prefix & TURN params,
    and (when join_token is valid & sync_password is enabled) sync the local Sunshine password back
    as the authoritative account password on the server.
    """
    base = cfg.normalized_server_url()
    url = f"{base}/lp-api/register"
    lang = active_lang(cfg.language)
    log(f"正在校验接入密钥并连接服务端: {url} ...")

    s = requests.Session()
    s.trust_env = not cfg.disable_system_proxy
    verify = not cfg.insecure_tls

    payload: dict[str, str] = {
        "client_id": cfg.client_id,
        "display_name": cfg.display_name.strip(),
    }
    if sync_password and cfg.sunshine_pass and evaluate_password_strength(cfg.sunshine_pass)[0]:
        payload["sync_password"] = cfg.sunshine_pass

    try:
        r = s.post(
            url,
            json=payload,
            headers={"Authorization": f"Bearer {cfg.join_token.strip()}", "Accept-Language": lang},
            verify=verify,
            timeout=15,
        )
    except requests.exceptions.SSLError as exc:
        msg_l = str(exc).lower()
        if "eof occurred in violation of protocol" in msg_l or "ssleoferror" in msg_l or "unexpected eof" in msg_l:
            raise RuntimeError(
                f"TLS 握手被中途断开（常见于本机代理/TUN 规则将服务端域名路由到异常节点，或防火墙拦截；请将服务端域名设为直连 DIRECT 后重试）：{exc}"
            ) from exc
        raise RuntimeError(tr(lang, "err_ssl", detail=exc)) from exc
    except Exception as exc:
        raise RuntimeError(tr(lang, "err_net", url=url, detail=exc)) from exc

    if r.status_code == 401:
        raise RuntimeError(tr(lang, "err_token_401"))
    if r.status_code != 200:
        raise RuntimeError(tr(lang, "err_hub_http", status=r.status_code, detail=r.text[:240]))

    data = r.json()
    bundle = AssignedBundle(
        node_id=str(data["node_id"]),
        url_prefix=str(data["url_prefix"]),
        turn_host=str(data.get("turn_host", "")),
        turn_port=int(data.get("turn_port", 3478)),
        turn_user=str(data.get("turn_user", "")),
        turn_pass=str(data.get("turn_pass", "")),
    )
    log(
        f"密钥校验通过！归属账号={data.get('owner', '')}, 节点={bundle.node_id}, "
        f"路径={bundle.url_prefix}/, TURN={bundle.turn_host}:{bundle.turn_port}"
    )
    if data.get("password_synced"):
        log("已以本机 Sunshine 密码为准，自动回传并更新服务端登录密码（零明文哈希存储）。")
    elif data.get("password_in_sync"):
        log("服务端登录密码已与本机 Sunshine 密码一致。")
    return bundle


def sync_password_to_hub(cfg: ClientConfig, log: Callable[[str], None]) -> bool:
    """Explicitly sync the verified local Sunshine password back to the server via personal join_token."""
    if not cfg.sunshine_pass or not evaluate_password_strength(cfg.sunshine_pass)[0]:
        return False
    base = cfg.normalized_server_url()
    url = f"{base}/lp-api/sync-password"
    lang = active_lang(cfg.language)
    s = requests.Session()
    s.trust_env = not cfg.disable_system_proxy
    try:
        r = s.post(
            url,
            json={"sync_password": cfg.sunshine_pass},
            headers={"Authorization": f"Bearer {cfg.join_token.strip()}", "Accept-Language": lang},
            verify=not cfg.insecure_tls,
            timeout=15,
        )
        if r.status_code == 200:
            d = r.json()
            if d.get("password_synced"):
                log("已核验本机 Sunshine 密码并自动回传更新服务端登录密码（零明文哈希存储）。")
            elif d.get("password_in_sync"):
                log("服务端登录密码已与本机 Sunshine 密码一致。")
            return True
        log(f"[警告] 回传同步服务端密码失败 (HTTP {r.status_code}): {r.text[:160]}")
        return False
    except Exception as exc:
        log(f"[警告] 回传同步服务端密码异常: {exc}")
        return False
