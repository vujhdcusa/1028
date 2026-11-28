/* 通行金鑰（FIDO2／WebAuthn，2026-11-28）：呼叫瀏覽器的 navigator.credentials，結果交給伺服器驗證。
 * 用法：按鈕加 data-passkey="login" 或 data-passkey="register"、data-options-url（拿挑戰值的網址）、
 *      data-form（送出結果的表單 id，表單裡要有 name="credential" 的隱藏欄位）。
 * 伺服器端：app/services/passkey.py、app/routes/two_factor.py */
(function () {
  "use strict";

  function b64urlToBuf(s) {
    s = s.replace(/-/g, "+").replace(/_/g, "/");
    while (s.length % 4) s += "=";
    var bin = atob(s), out = new Uint8Array(bin.length);
    for (var i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
    return out.buffer;
  }

  function bufToB64url(buf) {
    var bytes = new Uint8Array(buf), bin = "";
    for (var i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
    return btoa(bin).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  }

  function decodeOptions(o, kind) {
    o.challenge = b64urlToBuf(o.challenge);
    if (kind === "register") {
      o.user.id = b64urlToBuf(o.user.id);
      (o.excludeCredentials || []).forEach(function (c) { c.id = b64urlToBuf(c.id); });
    } else {
      (o.allowCredentials || []).forEach(function (c) { c.id = b64urlToBuf(c.id); });
    }
    return o;
  }

  function encodeCredential(cred) {
    if (typeof cred.toJSON === "function") {
      try { return JSON.stringify(cred.toJSON()); } catch (e) { /* 舊瀏覽器改用下面手動轉換 */ }
    }
    var r = cred.response, response = { clientDataJSON: bufToB64url(r.clientDataJSON) };
    if (r.attestationObject) {
      response.attestationObject = bufToB64url(r.attestationObject);
      if (r.getTransports) response.transports = r.getTransports();
    } else {
      response.authenticatorData = bufToB64url(r.authenticatorData);
      response.signature = bufToB64url(r.signature);
      if (r.userHandle) response.userHandle = bufToB64url(r.userHandle);
    }
    return JSON.stringify({
      id: cred.id, rawId: bufToB64url(cred.rawId), type: cred.type, response: response,
      clientExtensionResults: cred.getClientExtensionResults ? cred.getClientExtensionResults() : {},
      authenticatorAttachment: cred.authenticatorAttachment || null
    });
  }

  function csrf() {
    var el = document.querySelector('input[name="csrf_token"]');
    return el ? el.value : "";
  }

  function showError(button, message) {
    var box = document.getElementById(button.getAttribute("data-error") || "passkey-error");
    if (box) { box.textContent = message; box.hidden = false; } else { alert(message); }
  }

  function run(button) {
    var kind = button.getAttribute("data-passkey");
    var form = document.getElementById(button.getAttribute("data-form"));
    if (!window.PublicKeyCredential || !navigator.credentials) {
      showError(button, "這個瀏覽器不支援通行金鑰，請改用六位數驗證碼。");
      return;
    }
    button.disabled = true;
    fetch(button.getAttribute("data-options-url"), {
      method: "POST", credentials: "same-origin", headers: { "X-CSRFToken": csrf() }
    }).then(function (res) {
      return res.json().then(function (data) {
        if (!res.ok || data.error) throw new Error(data.error || "沒有拿到驗證資料，請重新整理再試。");
        return data;
      });
    }).then(function (options) {
      options = decodeOptions(options, kind);
      return kind === "register"
        ? navigator.credentials.create({ publicKey: options })
        : navigator.credentials.get({ publicKey: options });
    }).then(function (cred) {
      form.querySelector('input[name="credential"]').value = encodeCredential(cred);
      form.submit();
    }).catch(function (err) {
      button.disabled = false;
      var msg = err && err.name === "NotAllowedError"
        ? "已取消，或這台裝置沒有這個網址的通行金鑰。"
        : (err && err.message) || "通行金鑰沒有成功，請再試一次。";
      showError(button, msg);
    });
  }

  document.addEventListener("click", function (e) {
    var button = e.target.closest("[data-passkey]");
    if (!button) return;
    e.preventDefault();
    run(button);
  });
})();
