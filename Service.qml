import QtQuick
import Quickshell.Io
import "Model.js" as Model

Item {
  id: root

  readonly property string pluginDir: decodeURIComponent(String(Qt.resolvedUrl(".")).replace(/^file:\/\//, "")).replace(/\/$/, "")
  readonly property string helperPath: pluginDir + "/netextender-ctl.py"

  property var settings: ({})
  property bool panelOpen: false

  property bool installed: false
  property bool service: false
  property bool connected: false
  property bool pendingLogin: false
  property string cliVersion: ""
  property bool cliVersionMismatch: false
  property string connection: ""
  property string server: ""
  property string dnsSuffix: ""
  property string virtualIp: ""
  property string virtualIp6: ""
  property string protocol: ""
  property string dns: ""
  property string routes: ""
  property string routes6: ""
  property real throughput: 0
  property int connectedSeconds: 0
  property real sentBytes: 0
  property real recvBytes: 0
  property bool tunnelAll: false
  property var profiles: []
  property var manageSettings: ({})
  property var certificates: []
  property var logLines: []
  property string lastError: ""
  property string actionStatus: ""
  property string exportedPath: ""
  property string statusText: "Checking…"  // i18n: ignore
  property bool refreshing: false
  property bool connecting: false
  property bool adding: false
  property bool addPromptActive: false
  property string addPrompt: ""
  property string addDetail: ""
  property var addChoices: []
  property bool managing: false
  property bool statusReady: false
  property bool statusOk: false
  property bool lastErrorSticky: false
  property bool loginActive: false
  property string loginKind: ""
  property string loginPrompt: ""
  property string loginDetail: ""
  property bool loginSecret: false
  property var loginChoices: []
  property string loginInfo: ""

  property int _desired: -1
  readonly property bool active: _desired === -1 ? connected : (_desired === 1)
  readonly property int refreshIntervalSec: intSetting("refreshIntervalSec", 15, 5, 3600)
  readonly property bool busy: actionProcess.running || addProcess.running || manageProcess.running || loginProcess.running || connecting

  property string _statusOutput: ""
  property string _actionOutput: ""
  property string _actionKind: ""
  property string _addOutput: ""
  property string _addPayload: ""
  property string _addMode: ""
  property string _manageOutput: ""
  property string _managePayload: ""
  property string _manageKind: ""
  property var _pendingManage: null
  property bool _addSettled: false
  property bool _loginSettled: false
  property string _copyPayload: ""

  function setting(name, fallback) {
    var value = settings ? settings[name] : undefined
    return value === undefined || value === null ? fallback : value
  }

  function intSetting(name, fallback, min, max) {
    var n = parseInt(String(setting(name, fallback)), 10)
    if (!isFinite(n)) n = fallback
    if (n < min) n = min
    if (n > max) n = max
    return n
  }

  function helperCommand(args) {
    return ["python3", "-I", helperPath].concat(args)
  }

  function refresh() {
    if (statusProcess.running) return
    _statusOutput = ""
    refreshing = true
    pollWatchdog.restart()
    statusProcess.command = helperCommand(["status"])
    statusProcess.running = true
  }

  function refreshManage() {
    if (!installed || manageProcess.running || loginProcess.running) return
    startManage("manage", ["manage"], null)
  }

  function startManage(kind, args, payload) {
    managing = kind !== "manage"
    if (kind !== "manage") clearActionError()
    _manageKind = kind
    _manageOutput = ""
    _managePayload = payload ? JSON.stringify(payload) : ""
    manageProcess.stdinEnabled = !!payload
    manageProcess.command = helperCommand(args)
    manageProcess.running = true
  }

  function showActionError(message) {
    lastError = Model.plainText(message, 200)
    lastErrorSticky = lastError !== ""
  }

  function clearActionError() {
    lastErrorSticky = false
    lastError = ""
  }

  function applyStatus(raw) {
    var parsed
    try {
      parsed = JSON.parse(String(raw || ""))
    } catch (error) {
      statusReady = true
      statusOk = false
      if (!lastErrorSticky) lastError = "Status error"
      statusText = "Status error"
      return
    }
    statusReady = true
    statusOk = true
    installed = parsed.installed === true
    service = parsed.service === true
    connected = parsed.connected === true
    if (!installed || !service || connected || parsed.loginStatus === "clear") pendingLogin = false
    else if (parsed.pendingLogin === true || parsed.loginStatus === "pending") pendingLogin = true
    else if (parsed.loginStatus === undefined && parsed.ok === true) pendingLogin = false
    cliVersion = Model.plainText(parsed.cliVersion, 32)
    cliVersionMismatch = parsed.cliVersionMismatch === true
    if (_desired !== -1 && connected === (_desired === 1)) {
      _desired = -1
      connecting = false
    }
    connection = Model.plainText(parsed.connection, 64)
    server = Model.plainText(parsed.server, 128)
    dnsSuffix = Model.plainText(parsed.dnsSuffix, 128)
    virtualIp = Model.plainText(parsed.virtualIp, 64)
    virtualIp6 = Model.plainText(parsed.virtualIp6, 80)
    protocol = Model.plainText(parsed.protocol, 32)
    dns = Model.plainText(parsed.dns, 128)
    routes = Model.plainText(parsed.routes, 200)
    routes6 = Model.plainText(parsed.routes6, 200)
    throughput = Math.max(0, Number(parsed.throughput || 0) || 0)
    connectedSeconds = Math.max(0, parseInt(String(parsed.connectedSeconds || 0), 10) || 0)
    sentBytes = Math.max(0, Number(parsed.sentBytes || 0) || 0)
    recvBytes = Math.max(0, Number(parsed.recvBytes || 0) || 0)
    tunnelAll = parsed.tunnelAll === true
    profiles = Array.isArray(parsed.profiles) ? parsed.profiles.slice(0, 32) : []
    if (!lastErrorSticky) lastError = Model.plainText(parsed.error, 200)
    if (!installed) statusText = "Not installed"
    else if (!service) statusText = "Service stopped"
    else if (connected) statusText = connection !== "" ? ("Connected to " + connection) : "Connected"
    else statusText = "Disconnected"
  }

  function applyManage(raw) {
    var parsed
    try { parsed = JSON.parse(String(raw || "")) } catch (error) { parsed = null }
    if (!parsed || parsed.ok !== true) {
      showActionError((parsed && parsed.message) || raw || "Command failed")
      return
    }
    manageSettings = parsed.settings || ({})
    certificates = Array.isArray(parsed.certs) ? parsed.certs.slice(0, 16) : []
    logLines = Array.isArray(parsed.log) ? parsed.log.slice(-40) : []
  }

  function safeName(name) {
    return /^[A-Za-z0-9._-]{1,64}$/.test(String(name || ""))
  }

  function connectProfile(name) {
    if (!installed || loginProcess.running || actionProcess.running) return
    if (!safeName(name)) {
      showActionError("Unsafe connection name")
      return
    }
    if (connected) {
      showActionError("Disconnect NetExtender before starting another connection")
      return
    }
    loginCancelWatchdog.stop()
    settleTimer.stop()
    connecting = true
    _desired = 1
    loginActive = true
    loginKind = ""
    loginPrompt = ""
    loginDetail = ""
    loginSecret = false
    loginChoices = []
    loginInfo = ""
    _loginSettled = false
    clearActionError()
    loginProcess.stdinEnabled = true
    loginProcess.command = helperCommand(["connect-session", String(name)])
    loginProcess.running = true
  }

  function answerLogin(value) {
    if (!loginProcess.running) return
    loginProcess.write(JSON.stringify({ answer: String(value || "") }) + "\n")
    loginKind = ""
    loginPrompt = ""
    loginDetail = ""
    loginChoices = []
    loginSecret = false
  }

  function cancelLogin() {
    settleTimer.stop()
    loginActive = false
    connecting = false
    _desired = -1
    loginKind = ""
    loginPrompt = ""
    loginDetail = ""
    loginChoices = []
    loginSecret = false
    loginInfo = ""
    if (!loginProcess.running) {
      loginCancelWatchdog.stop()
      delayedRefresh.restart()
      return
    }
    _loginSettled = true
    loginProcess.write(JSON.stringify({ cancel: true }) + "\n")
    loginCancelWatchdog.restart()
  }

  function handleLoginLine(line) {
    if (_loginSettled) return
    var parsed = null
    try { parsed = JSON.parse(String(line || "")) } catch (error) { parsed = null }
    if (!parsed) return
    if (parsed.event === "prompt") {
      loginKind = String(parsed.kind || "")
      loginPrompt = Model.plainText(parsed.prompt, 180)
      loginDetail = Model.plainText(parsed.detail, 1200)
      loginSecret = parsed.secret === true
      loginChoices = Array.isArray(parsed.choices) ? parsed.choices.slice(0, 12) : []
      loginInfo = ""
      loginActive = true
    } else if (parsed.event === "info") {
      loginInfo = Model.plainText(parsed.kind || "info", 32)
      loginActive = true
    } else if (parsed.event === "done") {
      finishLogin(parsed)
    }
  }

  function finishLogin(parsed) {
    if (_loginSettled) return
    _loginSettled = true
    loginCancelWatchdog.stop()
    loginActive = false
    loginKind = ""
    loginPrompt = ""
    loginDetail = ""
    loginChoices = []
    loginSecret = false
    loginInfo = ""
    if (parsed && parsed.ok === true) {
      clearActionError()
      if (parsed.warning) showActionError(parsed.warning)
      _desired = 1
      connecting = true
      settleTimer.ticks = 0
      settleTimer.restart()
    } else {
      settleTimer.stop()
      _desired = -1
      connecting = false
      showActionError((parsed && parsed.message) || "Login failed")
    }
    delayedRefresh.restart()
  }

  function disconnectVpn() {
    if (!installed || actionProcess.running) return
    if (loginProcess.running) cancelLogin()
    connecting = false
    _desired = 0
    clearActionError()
    _actionKind = "disconnect"
    _actionOutput = ""
    actionProcess.command = helperCommand(["disconnect"])
    actionProcess.running = true
    settleTimer.ticks = 0
    settleTimer.restart()
  }

  function cancelPendingLogin() {
    if (!installed || loginProcess.running || actionProcess.running) return
    clearActionError()
    _actionKind = "cancel-login"
    _actionOutput = ""
    actionProcess.command = helperCommand(["cancel-login"])
    actionProcess.running = true
  }

  function toggle() {
    if (!installed) return
    if (loginActive || connecting || loginProcess.running) {
      cancelLogin()
      return
    }
    if (busy) return
    if (active) {
      disconnectVpn()
      return
    }
    if (profiles.length === 1 && profiles[0] && profiles[0].safe) {
      connectProfile(profiles[0].name)
      return
    }
    if (root.panelOpen) return
  }

  function runManage(kind, args, payload) {
    if (!installed) {
      showActionError("NetExtender is not installed")
      return
    }
    if (loginProcess.running) return
    if (manageProcess.running) {
      if (_manageKind === "manage") {
        _pendingManage = { kind: kind, args: args, payload: payload }
        managing = true
        clearActionError()
      }
      return
    }
    startManage(kind, args, payload)
  }

  function startSave(mode, fields) {
    if (addProcess.running) return
    if (!statusReady) {
      refresh()
      showActionError("Still checking NetExtender")
      addFinished(false)
      return
    }
    if (!installed) {
      showActionError("NetExtender is not installed")
      addFinished(false)
      return
    }
    addCancelWatchdog.stop()
    adding = true
    addPromptActive = false
    addPrompt = ""
    addDetail = ""
    addChoices = []
    clearActionError()
    _addSettled = false
    _addMode = mode
    _addOutput = ""
    _addPayload = JSON.stringify(fields || {})
    addProcess.stdinEnabled = true
    addProcess.command = helperCommand([mode === "edit" ? "edit-session" : "add-session"])
    addProcess.running = true
    addWatchdog.restart()
  }

  function addProfile(fields) {
    startSave("add", fields)
  }

  function editProfile(fields) {
    startSave("edit", fields)
  }

  function answerAdd(value) {
    if (!addProcess.running) return
    var answer = String(value || "")
    addProcess.write(JSON.stringify({ answer: answer }) + "\n")
    addChoices = []
    if (answer.toLowerCase() !== "v") {
      addPromptActive = false
      addPrompt = ""
      addDetail = ""
    }
    addWatchdog.restart()
  }

  function handleAddLine(line) {
    if (_addSettled) return
    var parsed = null
    try { parsed = JSON.parse(String(line || "")) } catch (error) { parsed = null }
    if (!parsed) return
    if (parsed.event === "prompt") {
      addWatchdog.stop()
      addPrompt = Model.plainText(parsed.prompt, 180)
      addDetail = Model.plainText(parsed.detail, 1200)
      addChoices = Array.isArray(parsed.choices) ? parsed.choices.slice(0, 12) : []
      addPromptActive = true
    } else if (parsed.event === "done") {
      finishAdd(parsed)
    }
  }

  function finishAdd(parsed) {
    if (_addSettled) return
    _addSettled = true
    addWatchdog.stop()
    addCancelWatchdog.stop()
    adding = false
    addPromptActive = false
    addPrompt = ""
    addDetail = ""
    addChoices = []
    var fallback = _addMode === "edit" ? "Could not update the connection" : "Could not add the connection"
    if (parsed && parsed.ok === true) {
      clearActionError()
      if (parsed.warning) showActionError(parsed.warning)
      addFinished(true)
    } else {
      showActionError((parsed && parsed.message) || fallback)
      addFinished(false)
    }
    delayedRefresh.restart()
  }

  function deleteProfile(name) {
    if (!safeName(name)) {
      showActionError("Unsafe connection name")
      return
    }
    runManage("delete", ["delete", String(name)], null)
  }

  function forgetPassword(name) {
    if (!safeName(name)) {
      showActionError("Unsafe connection name")
      return
    }
    runManage("forget-password", ["forget-password", String(name)], null)
  }

  function saveSettings(fields) {
    runManage("settings", ["settings"], fields || {})
  }

  function saveProxy(fields) {
    runManage("proxy", ["proxy"], fields || {})
  }

  function addCertificate(path, password) {
    runManage("cert-add", ["cert-add"], { path: String(path || ""), password: String(password || "") })
  }

  function pickCertificate(title) {
    if (!installed || pickerProcess.running || loginProcess.running) return
    if (manageProcess.running && _manageKind !== "manage") return
    pickerProcess.command = ["omarchy-file-select", "--title", String(title || "NetExtender certificate"), "--extensions", "p12 pfx"]
    pickerProcess.running = true
  }

  function deleteCertificate(certId) {
    runManage("cert-del", ["cert-del", String(certId || "")], null)
  }

  function exportLogs() {
    runManage("log-export", ["log-export"], null)
  }

  function setDebugLog(enabled) {
    runManage("log-debug", ["log-debug", enabled ? "on" : "off"], null)
  }

  function cancelAdd() {
    addWatchdog.stop()
    _addSettled = true
    adding = false
    addPromptActive = false
    addPrompt = ""
    addDetail = ""
    addChoices = []
    if (!addProcess.running) {
      addCancelWatchdog.stop()
      return
    }
    addProcess.write(JSON.stringify({ cancel: true }) + "\n")
    addCancelWatchdog.restart()
  }

  function cancelManage() {
    _pendingManage = null
    if (manageProcess.running && _manageKind !== "manage") {
      manageProcess.running = false
      managing = false
      delayedRefresh.restart()
    }
  }

  function copyText(value) {
    var text = String(value || "")
    if (text === "" || copyProcess.running) return false
    _copyPayload = text
    copyProcess.stdinEnabled = true
    copyProcess.command = ["wl-copy"]
    copyProcess.running = true
    return true
  }

  Timer {
    id: refreshTimer
    interval: root.refreshIntervalSec * 1000
    repeat: true
    running: true
    triggeredOnStart: true
    onTriggered: root.refresh()
  }

  Timer {
    interval: 2000
    repeat: true
    running: root.panelOpen || root.connecting || root._desired !== -1
    onTriggered: root.refresh()
  }

  Timer {
    id: pollWatchdog
    interval: 12000
    repeat: false
    onTriggered: {
      if (statusProcess.running) statusProcess.running = false
    }
  }

  Timer {
    id: settleTimer
    property int ticks: 0
    interval: 1500
    repeat: true
    running: false
    onTriggered: {
      settleTimer.ticks += 1
      root.refresh()
      if (settleTimer.ticks >= 8) {
        settleTimer.ticks = 0
        settleTimer.running = false
        root._desired = -1
        root.connecting = false
      }
    }
  }

  Process {
    id: statusProcess
    running: false
    command: []
    stdout: StdioCollector { id: statusStdout; waitForEnd: true; onStreamFinished: root._statusOutput = text }
    onExited: function(exitCode) {
      root.refreshing = false
      pollWatchdog.stop()
      var stdout = String(statusStdout.text || root._statusOutput || "")
      if (exitCode === 0) root.applyStatus(stdout)
      else {
        root.statusReady = true
        root.statusOk = false
        if (!root.lastErrorSticky) root.lastError = Model.plainText(stdout || "Status error", 200)
      }
    }
  }

  Process {
    id: actionProcess
    running: false
    command: []
    stdout: StdioCollector { id: actionStdout; waitForEnd: true; onStreamFinished: root._actionOutput = text }
    onExited: function(exitCode) {
      var stdout = String(actionStdout.text || root._actionOutput || "")
      var kind = root._actionKind
      root._actionKind = ""
      var parsed = null
      try { parsed = JSON.parse(stdout) } catch (error) { parsed = null }
      if (exitCode !== 0 || !parsed || parsed.ok !== true) {
        if (kind === "disconnect") {
          root._desired = -1
          root.connecting = false
        }
        const fallback = kind === "cancel-login" ? "Could not cancel the pending login" : "Disconnect failed"
        root.showActionError((parsed && parsed.message) || stdout || fallback)
      } else if (kind === "cancel-login") {
        root.pendingLogin = false
        root.clearActionError()
      }
      delayedRefresh.restart()
    }
  }

  Process {
    id: addProcess
    running: false
    command: []
    stdinEnabled: true
    stdout: SplitParser { onRead: function(line) { root.handleAddLine(line) } }
    onStarted: {
      write(root._addPayload + "\n")
    }
    onExited: function(exitCode) {
      addWatchdog.stop()
      addCancelWatchdog.stop()
      root.adding = false
      root.addPromptActive = false
      root.addPrompt = ""
      root.addDetail = ""
      root.addChoices = []
      if (root._addSettled) {
        root._addSettled = false
        delayedRefresh.restart()
        return
      }
      var fallback = root._addMode === "edit" ? "Could not update the connection" : "Could not add the connection"
      root.finishAdd({ ok: exitCode === 0, message: fallback })
    }
  }

  Process {
    id: manageProcess
    running: false
    command: []
    stdinEnabled: false
    stdout: StdioCollector { id: manageStdout; waitForEnd: true; onStreamFinished: root._manageOutput = text }
    onStarted: {
      if (root._managePayload !== "") {
        write(root._managePayload + "\n")
        stdinEnabled = false
      }
    }
    onExited: function(exitCode) {
      var stdout = String(manageStdout.text || root._manageOutput || "")
      if (root._manageKind === "manage") {
        if (exitCode === 0) root.applyManage(stdout)
        else if (!root._pendingManage) root.showActionError(stdout || "Command failed")
        if (root._pendingManage) {
          const pending = root._pendingManage
          root._pendingManage = null
          root.startManage(pending.kind, pending.args, pending.payload)
          return
        }
        root.managing = false
        return
      }
      root.managing = false
      var parsed = null
      try { parsed = JSON.parse(stdout) } catch (error) { parsed = null }
      if (parsed && parsed.ok === true) {
        root.clearActionError()
        if (parsed.warning) root.showActionError(parsed.warning)
        if (parsed.path) {
          root.exportedPath = Model.plainText(parsed.path, 180)
          root.actionStatus = ""
        }
        root.manageFinished(true, root._manageKind)
      } else {
        root.showActionError((parsed && parsed.message) || stdout || "Command failed")
        root.manageFinished(false, root._manageKind)
      }
      root.refreshManage()
      delayedRefresh.restart()
    }
  }

  Process {
    id: pickerProcess
    running: false
    command: []
    stdout: StdioCollector { id: pickerStdout; waitForEnd: true }
    onExited: function(exitCode) {
      if (exitCode !== 0) return
      var path = String(pickerStdout.text || "").trim().split("\n")[0]
      if (path !== "") root.certificateChosen(path)
    }
  }

  Process {
    id: loginProcess
    running: false
    command: []
    stdinEnabled: true
    stdout: SplitParser { onRead: function(line) { root.handleLoginLine(line) } }
    onExited: function(exitCode) {
      loginCancelWatchdog.stop()
      if (root._loginSettled) {
        root._loginSettled = false
        delayedRefresh.restart()
        return
      }
      if (root.loginActive || root.connecting) {
        root.finishLogin({ ok: exitCode === 0 && root.connected, message: exitCode === 0 ? "Connected" : "Login failed" })
      }
    }
  }

  Process {
    id: copyProcess
    running: false
    command: []
    stdinEnabled: true
    onStarted: {
      write(root._copyPayload)
      stdinEnabled = false
    }
    onExited: function(exitCode) {
      root._copyPayload = ""
      root.copied(exitCode === 0)
    }
  }

  signal addFinished(bool ok)
  signal manageFinished(bool ok, string kind)
  signal certificateChosen(string path)
  signal copied(bool ok)

  Timer {
    id: loginCancelWatchdog
    interval: 3000
    repeat: false
    onTriggered: {
      if (loginProcess.running) loginProcess.running = false
      delayedRefresh.restart()
    }
  }

  Timer {
    id: addCancelWatchdog
    interval: 3000
    repeat: false
    onTriggered: {
      if (addProcess.running) addProcess.running = false
      delayedRefresh.restart()
    }
  }

  Timer {
    id: addWatchdog
    interval: 50000
    repeat: false
    onTriggered: {
      if (!addProcess.running || root._addSettled) return
      root._addSettled = true
      addProcess.running = false
      root.adding = false
      root.addPromptActive = false
      root.addPrompt = ""
      root.addDetail = ""
      root.addChoices = []
      root.showActionError("Saving the connection timed out")
      root.addFinished(false)
    }
  }

  Timer {
    id: delayedRefresh
    interval: 700
    repeat: false
    onTriggered: root.refresh()
  }
}
