"""通行金鑰（FIDO2／WebAuthn，2026-11-28）：登入第二步的另一種方式。

- 風險評鑑 R2（釣魚）：瀏覽器只會對「註冊時的網域」使用這把金鑰，假網站拿不到，六位數驗證碼做不到這點。
- 風險評鑑 R3（手機遺失）：電腦上的通行金鑰和手機上的驗證碼兩種方式，掉一種還能登入。
- 必須先開啟六位數驗證碼才能加通行金鑰；驗證碼是基本款，通行金鑰是加強。
- 一次性挑戰值存在 session，5 分鐘內有效、用一次就清掉；只存公鑰。
- 網域（RP ID）取自這次連線的主機名稱；IP 位址不能當網域，本機請用 http://localhost:埠號。
  設了 PASSKEY_RP_IDS（逗號分隔）就只接受清單裡的網域。
套件：webauthn（Duo Labs，PyPI）。
"""
import ipaddress
import json
import time
from datetime import datetime, timezone

from flask import current_app, request, session
from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from app.extensions import db
from app.models import UserPasskey
from app.services import audit_service

CHALLENGE_KEY = "passkey_challenge"
CHALLENGE_SECONDS = 5 * 60
MAX_PER_USER = 10


# 功能 C-38、C-39｜共用程式
class PasskeyError(Exception):
    """給使用者看的錯誤訊息。"""


def _now():
    return datetime.now(timezone.utc)


def _is_ip(name):
    try:
        ipaddress.ip_address(name)
        return True
    except ValueError:
        return False


# 功能 C-38、C-39｜共用程式
def relying_party():
    """這次連線的網域與來源（origin）；不合規定時丟出 PasskeyError。"""
    host = request.host
    if host.startswith("["):  # IPv6 位址，例如 [::1]:5000
        raise PasskeyError("通行金鑰不能用 IP 位址開啟，請改用 localhost 或公開網址。")
    hostname = host.split(":")[0]
    if _is_ip(hostname):
        raise PasskeyError("通行金鑰不能用 IP 位址開啟，請把網址的 " + hostname + " 換成 localhost。")
    allowed = [h.strip().lower() for h in (current_app.config.get("PASSKEY_RP_IDS") or "").split(",") if h.strip()]
    if allowed and hostname.lower() not in allowed:
        raise PasskeyError("這個網址沒有開放通行金鑰。")
    if request.scheme != "https" and hostname != "localhost":
        raise PasskeyError("通行金鑰只能在 https 網址或 localhost 使用。")
    return hostname.lower(), f"{request.scheme}://{host}"


# 列出使用者登記的免密碼登入裝置（通行金鑰）
# 讀寫的資料表：通行金鑰
# 功能 C-38、C-39｜共用程式
def passkeys_for(user, rp_id=None):
    query = UserPasskey.query.filter_by(user_id=user.id)
    if rp_id:
        query = query.filter_by(rp_id=rp_id)
    return query.order_by(UserPasskey.created_at).all()


# 使用者登記了幾把通行金鑰
# 讀寫的資料表：通行金鑰
# 功能 C-37、C-39｜共用程式
def count(user):
    return UserPasskey.query.filter_by(user_id=user.id).count()


def _save_challenge(purpose, user, challenge, rp_id):
    session[CHALLENGE_KEY] = {"purpose": purpose, "user_id": user.id, "challenge": bytes_to_base64url(challenge),
                              "rp_id": rp_id, "at": time.time()}


def _take_challenge(purpose, user):
    saved = session.pop(CHALLENGE_KEY, None)
    if (not saved or saved.get("purpose") != purpose or saved.get("user_id") != user.id
            or time.time() - saved.get("at", 0) > CHALLENGE_SECONDS):
        raise PasskeyError("驗證逾時，請再按一次。")
    return base64url_to_bytes(saved["challenge"]), saved["rp_id"]


# 讀寫的資料表：通行金鑰
# 功能 C-39｜共用程式
def registration_options(user):
    """新增通行金鑰的第一步：回傳給瀏覽器的 JSON 字串。"""
    if not user.two_factor_enabled:
        raise PasskeyError("請先開啟六位數驗證碼，再加通行金鑰。")
    if count(user) >= MAX_PER_USER:
        raise PasskeyError(f"每個帳號最多 {MAX_PER_USER} 把通行金鑰，請先移除不用的。")
    rp_id, _origin = relying_party()
    options = generate_registration_options(
        rp_id=rp_id,
        rp_name=current_app.config.get("TWO_FACTOR_ISSUER", "學習歷程系統"),
        user_name=user.username,
        user_id=str(user.id).encode(),
        user_display_name=user.display_name,
        authenticator_selection=AuthenticatorSelectionCriteria(
            resident_key=ResidentKeyRequirement.PREFERRED,
            user_verification=UserVerificationRequirement.REQUIRED,
        ),
        exclude_credentials=[PublicKeyCredentialDescriptor(id=base64url_to_bytes(p.credential_id))
                             for p in passkeys_for(user, rp_id)],
    )
    _save_challenge("register", user, options.challenge, rp_id)
    return options_to_json(options)


# 完成通行金鑰登記
# 讀寫的資料表：操作稽核紀錄、通行金鑰
# 功能 C-39｜共用程式
def finish_registration(user, credential_json, name):
    challenge, rp_id = _take_challenge("register", user)
    _rp, origin = relying_party()
    if _rp != rp_id:
        raise PasskeyError("網址變了，請重新新增。")
    try:
        verified = verify_registration_response(credential=credential_json, expected_challenge=challenge,
                                                expected_rp_id=rp_id, expected_origin=origin,
                                                require_user_verification=True)
    except Exception:  # 套件會丟出好幾種錯誤，對使用者都是「沒成功」
        raise PasskeyError("沒有完成新增通行金鑰，請再試一次。")
    credential_id = bytes_to_base64url(verified.credential_id)
    if UserPasskey.query.filter_by(credential_id=credential_id).first():
        raise PasskeyError("這把通行金鑰已經加過了。")
    passkey = UserPasskey(user_id=user.id, credential_id=credential_id,
                          public_key=bytes_to_base64url(verified.credential_public_key),
                          sign_count=verified.sign_count, rp_id=rp_id,
                          name=(name or "").strip()[:60] or "我的裝置")
    db.session.add(passkey)
    db.session.flush()
    audit_service.record(user, "passkey.add", "user", user.id, detail={"passkey_id": passkey.id, "rp_id": rp_id})
    return passkey


# 讀寫的資料表：通行金鑰
# 功能 C-38｜共用程式
def authentication_options(user):
    """登入第二步用通行金鑰：回傳給瀏覽器的 JSON 字串。"""
    rp_id, _origin = relying_party()
    keys = passkeys_for(user, rp_id)
    if not keys:
        raise PasskeyError("這個網址還沒有註冊通行金鑰，請改用六位數驗證碼。")
    options = generate_authentication_options(
        rp_id=rp_id,
        allow_credentials=[PublicKeyCredentialDescriptor(id=base64url_to_bytes(p.credential_id)) for p in keys],
        user_verification=UserVerificationRequirement.REQUIRED,
    )
    _save_challenge("login", user, options.challenge, rp_id)
    return options_to_json(options)


# 讀寫的資料表：操作稽核紀錄、通行金鑰
# 功能 C-38｜共用程式
def finish_authentication(user, credential_json):
    """成功回傳那把 UserPasskey；失敗丟出 PasskeyError。"""
    challenge, rp_id = _take_challenge("login", user)
    _rp, origin = relying_party()
    try:
        credential_id = json.loads(credential_json)["id"]
    except (ValueError, KeyError, TypeError):
        raise PasskeyError("沒有完成通行金鑰驗證，請再試一次。")
    passkey = UserPasskey.query.filter_by(user_id=user.id, credential_id=credential_id, rp_id=rp_id).first()
    if passkey is None or _rp != rp_id:
        raise PasskeyError("這把通行金鑰不屬於這個帳號或這個網址。")
    try:
        verified = verify_authentication_response(credential=credential_json, expected_challenge=challenge,
                                                  expected_rp_id=rp_id, expected_origin=origin,
                                                  credential_public_key=base64url_to_bytes(passkey.public_key),
                                                  credential_current_sign_count=passkey.sign_count,
                                                  require_user_verification=True)
    except Exception:
        raise PasskeyError("沒有完成通行金鑰驗證，請再試一次。")
    passkey.sign_count = verified.new_sign_count
    passkey.last_used_at = _now()
    audit_service.record(user, "passkey.login", "user", user.id, detail={"passkey_id": passkey.id})
    return passkey


# 替通行金鑰改名
# 讀寫的資料表：通行金鑰
# 功能 C-39｜共用程式
def rename(user, passkey_id, name):
    passkey = UserPasskey.query.filter_by(id=passkey_id, user_id=user.id).first()
    if passkey is None:
        return False
    passkey.name = (name or "").strip()[:60] or passkey.name
    return True


# 移除一把通行金鑰（留紀錄）
# 讀寫的資料表：操作稽核紀錄、通行金鑰
# 功能 C-39｜共用程式
def remove(user, passkey_id, actor):
    passkey = UserPasskey.query.filter_by(id=passkey_id, user_id=user.id).first()
    if passkey is None:
        return False
    db.session.delete(passkey)
    audit_service.record(actor, "passkey.remove", "user", user.id, detail={"passkey_id": passkey_id})
    return True


# 讀寫的資料表：通行金鑰
# 功能 A-03、C-39｜共用程式
def remove_all(user):
    """重設雙重驗證時一起清掉（app/services/two_factor.py 的 reset）。"""
    UserPasskey.query.filter_by(user_id=user.id).delete()
