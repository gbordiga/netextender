function plainText(value, limit) {
  var text = String(value || "").replace(/\u0000/g, "")
  var max = limit === undefined ? 160 : limit
  if (text.length > max) text = text.substring(0, max - 1) + "…"
  return text
}

function formatBytes(value, formatNumber) {
  var n = Number(value || 0)
  if (!isFinite(n) || n < 0) n = 0
  var fmt = typeof formatNumber === "function" ? formatNumber : function(v, d) {
    return d === undefined ? String(v) : Number(v).toFixed(d)
  }
  if (n < 1024) return fmt(Math.round(n)) + " B"
  if (n < 1024 * 1024) return fmt(n / 1024, 1) + " KB"
  if (n < 1024 * 1024 * 1024) return fmt(n / (1024 * 1024), 1) + " MB"
  return fmt(n / (1024 * 1024 * 1024), 1) + " GB"
}

function formatDuration(seconds, formatNumber) {
  var total = Math.max(0, parseInt(String(seconds || 0), 10) || 0)
  var fmt = typeof formatNumber === "function" ? formatNumber : function(v) { return String(v) }
  var hours = Math.floor(total / 3600)
  var minutes = Math.floor((total % 3600) / 60)
  var secs = total % 60
  if (hours > 0) return fmt(hours) + ":" + String(minutes).padStart(2, "0") + ":" + String(secs).padStart(2, "0")
  return fmt(minutes) + ":" + String(secs).padStart(2, "0")
}

function profileLabel(profile) {
  if (!profile) return ""
  var name = plainText(profile.name, 64)
  var server = plainText(profile.server, 128)
  if (name !== "" && server !== "") return name
  return name || server
}

function profileDetail(profile) {
  if (!profile) return ""
  var parts = []
  var server = plainText(profile.server, 128)
  var user = plainText(profile.username, 64)
  var domain = plainText(profile.domain, 64)
  if (server !== "") parts.push(server)
  if (user !== "") parts.push(user)
  if (domain !== "") parts.push(domain)
  var cert = plainText(profile.clientCert, 64)
  if (cert !== "") parts.push(cert)
  return parts.join(" · ")
}

function errorKey(message) {
  var keys = {
    "Disconnect NetExtender before adding a connection": "error.connected",
    "Disconnect NetExtender before changing a connection": "error.connectedChange",
    "Disconnect NetExtender before changing settings": "error.connectedSettings",
    "Disconnect NetExtender before changing the proxy": "error.connectedProxy",
    "Disconnect NetExtender before changing certificates": "error.connectedCert",
    "Disconnect NetExtender before starting another connection": "error.connectedOther",
    "Login failed": "error.login",
    "The saved password was rejected": "error.savedPassword",
    "The password could not be saved in the keyring": "error.keyring",
    "Could not forget the saved password": "error.forgetPassword",
    "NetExtender is still waiting for the verification code": "error.pendingOtp",
    "Another NetExtender login is already in progress": "error.loginInProgress",
    "Could not cancel the pending login": "error.cancelPendingLogin",
    "Could not verify that the pending login ended": "error.cancelPendingLoginVerify",
    "Login timed out": "error.loginTimeout",
    "Login canceled": "error.loginCanceled",
    "Canceled": "error.canceled",
    "Login answer contains unsupported characters": "error.loginAnswer",
    "Choose a .p12 or .pfx certificate file": "error.certFile",
    "Certificate password contains unsupported characters": "error.certPassword",
    "Enter a proxy server as host:port": "error.proxyServer",
    "MTU must be a number from 1000 to 9000": "error.mtu",
    "Could not save settings": "error.settings",
    "Could not export logs": "error.logs",
    "Could not change the debug log": "error.debug",
    "That connection does not exist": "error.missingProfile",
    "Could not update the connection": "error.edit",
    "Could not delete the connection": "error.delete",
    "Still checking NetExtender": "error.checking",
    "NetExtender is not installed": "error.missing",
    "Unsafe connection name": "error.unsafe",
    "Saving the connection timed out": "error.timeout",
    "Could not add the connection": "error.add",
    "Status error": "error.status",
    "Command failed": "error.command",
    "The server certificate is not trusted": "error.trust",
    "The server certificate is not verified": "warning.unverifiedCert",
    "Invalid server address": "error.server",
    "That connection name already exists": "error.exists",
    "The server asked for a domain and the save timed out": "error.domainTimeout",
    "nxcli is not installed": "error.nxcli",
    "nxcli needs a terminal": "error.terminal",
    "NetExtender service is not reachable": "error.service",
    "NetExtender service is stopped": "error.stopped",
    "timed out": "error.timeout",
    "nxcli output was too large": "error.output",
    "Terminal launcher is missing": "error.launcher",
    "NetExtender GUI is missing": "error.gui",
    "Connection details are not valid JSON": "error.details",
    "Connection details are missing": "error.details",
    "Use a connection name with letters, numbers, dots, dashes, or underscores": "error.name",
    "Enter a server host name or IP address": "error.server",
    "Username contains unsupported characters": "error.username",
    "Password contains unsupported characters": "error.password",
    "Domain contains unsupported characters": "error.domain",
    "Protocol must be Auto, WireGuard, TLS, or DTLS": "error.protocol",
    "Disconnect failed": "error.disconnect",
    "Could not disable the proxy": "error.proxyDisable",
    "Could not save the proxy": "error.proxySave",
    "nxcli did not prompt for the proxy password": "error.proxyPasswordPrompt",
    "Could not remove the certificate": "error.certRemove",
    "Saving settings timed out": "error.settingsTimeout",
    "Could not create the log export folder": "error.logFolder",
    "Browser name contains unsupported characters": "error.browser",
    "Unknown certificate": "error.certUnknown",
    "Unknown command": "error.commandUnknown"
  }
  return keys[String(message || "")] || ""
}

function formatFingerprint(raw) {
  var hex = String(raw || "").replace(/[^0-9a-fA-F]/g, "").toUpperCase()
  if (hex === "") return String(raw || "").trim()
  var bytes = []
  for (var i = 0; i < hex.length; i += 2) {
    bytes.push(hex.substring(i, Math.min(i + 2, hex.length)))
  }
  var lines = []
  for (var j = 0; j < bytes.length; j += 8) {
    lines.push(bytes.slice(j, j + 8).join(":"))
  }
  return lines.join("\n")
}

function parseCertDetail(text) {
  var raw = String(text || "").replace(/\u0000/g, "").trim()
  if (raw === "") return { warning: "", fields: [], fingerprints: [], other: [] }
  var lines = raw.split("\n")
  var warning = ""
  var fields = []
  var fingerprints = []
  var other = []
  for (var i = 0; i < lines.length; i++) {
    var line = lines[i].trim()
    if (line === "") continue
    var match = line.match(/^([^:]+?)\s*:\s*(.*)$/)
    if (!match) {
      other.push(line)
      continue
    }
    var key = match[1].trim()
    var val = match[2].trim()
    var low = key.toLowerCase()
    if (low === "server certificate issue" || low === "certificate warning") {
      warning = val
    } else if (low === "sha256" || low === "sha-256") {
      var fp256 = val.replace(/\s+/g, "")
      fingerprints.push({ label: "SHA-256", raw: fp256, formatted: formatFingerprint(fp256) })
    } else if (low === "sha1" || low === "sha-1") {
      var fp1 = val.replace(/\s+/g, "")
      fingerprints.push({ label: "SHA-1", raw: fp1, formatted: formatFingerprint(fp1) })
    } else if (
      low === "subject" ||
      low === "issuer" ||
      low === "serial number" ||
      low === "not before" ||
      low === "not after" ||
      low === "certificate issue to" ||
      low === "certificate issue by"
    ) {
      fields.push({ key: key, value: val })
    } else {
      other.push(line)
    }
  }
  return { warning: warning, fields: fields, fingerprints: fingerprints, other: other }
}

function tooltip(snapshot, connectedLabel, disconnectedLabel) {
  if (!snapshot || snapshot.installed === false) return disconnectedLabel
  if (snapshot.connected) {
    var bits = [connectedLabel]
    if (snapshot.connection) bits.push(plainText(snapshot.connection, 64))
    if (snapshot.virtualIp) bits.push(plainText(snapshot.virtualIp, 64))
    return bits.join(" · ")
  }
  return disconnectedLabel
}
