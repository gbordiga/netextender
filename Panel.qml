pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "Model.js" as Model

Panel {
  id: root
  moduleName: "io.github.gbordiga.nx-vpn-panel"
  ipcTarget: "io.github.gbordiga.nx-vpn-panel"
  manageIpc: false

  readonly property var loadedPanel: panel.loadedContent
  readonly property var panelFlick: loadedPanel ? loadedPanel.panelFlick : null
  readonly property var profileColumn: loadedPanel ? loadedPanel.profileColumn : null
  readonly property var addButton: loadedPanel ? loadedPanel.addButton : null
  readonly property var addCertPrompt: loadedPanel ? loadedPanel.addCertPrompt : null
  readonly property var formError: loadedPanel ? loadedPanel.formError : null
  readonly property var manageColumn: loadedPanel ? loadedPanel.manageColumn : null

  // Look-tool overrides: `omarchy agent look plugin … --set preview=true --set previewActive=true`
  property bool preview: false
  property bool previewActive: false

  property string focusSection: "header"
  property int profileIndex: 0
  property int manageIndex: 0
  property string actionFocus: "edit"
  property bool cursorActive: false
  property bool formOpen: false
  property bool detailsOpen: false
  property bool manageFieldActive: false
  property string page: "main"
  property string formMode: "add"
  property string formName: ""
  property string formServer: ""
  property string formUsername: ""
  property string formDomain: ""
  property string formPassword: ""
  property bool formPasswordSaved: false
  property string formProtocol: "Auto"
  property bool deleteArmed: false
  property bool cancelPendingArmed: false
  property string loginAnswer: ""
  property int loginChoiceIndex: 0
  property string certPassword: ""
  property string pendingCertPath: ""
  property int settingsMtu: 1420
  property bool settingsTls: false
  property bool settingsUpgrade: false
  property string settingsBrowser: "default"
  property bool proxyEnabled: false
  property string proxyServer: ""
  property string proxyUser: ""
  property string proxyPassword: ""
  property string proxyBypass: ""
  property string copiedKey: ""
  property string _pendingCopyKey: ""
  readonly property string installCommand: "yay -S netextender"
  readonly property string startServiceCommand: "systemctl enable --now NEService.service"
  readonly property bool showServiceStopped: !preview && nx.statusReady && nx.statusOk && installed && !service && page === "main" && !loginActive
  readonly property var protocolChoices: ["Auto", "WireGuard", "TLS", "DTLS"]
  readonly property var browserChoices: [
    { value: "default", label: strings.t("settings.browserDefault") },
    { value: "firefox", label: "Firefox" },
    { value: "chrome", label: "Chrome" },
    { value: "brave", label: "Brave" },
    { value: "edge", label: "Edge" },
    { value: "opera", label: "Opera" }
  ]
  readonly property var manageTargets: ["certs", "settings", "proxy", "logs"]
  readonly property bool settingsHasCursor: cursorActive && focusSection === "settings"
  readonly property bool detailsHasCursor: cursorActive && focusSection === "details"

  Commons.Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  readonly property var barHost: bar
  readonly property var styleFont: Style.font
  readonly property var styleSpacing: Style.spacing
  readonly property color foreground: barHost ? barHost.foreground : Commons.Color.foreground
  readonly property color urgent: barHost ? barHost.urgent : Commons.Color.urgent
  readonly property color dim: Qt.darker(foreground, 1.55)
  readonly property string fontFamily: barHost ? barHost.fontFamily : styleFont.family
  readonly property bool installed: preview ? true : nx.installed
  readonly property bool service: preview ? true : nx.service
  readonly property bool active: preview ? previewActive : nx.active
  readonly property bool busy: preview ? false : nx.busy
  readonly property var profiles: preview ? previewProfiles : nx.profiles
  readonly property string connection: preview && previewActive ? "office" : nx.connection
  readonly property string server: preview && previewActive ? "vpn.example.test" : nx.server
  readonly property string dnsSuffix: preview && previewActive ? "office.example.test" : nx.dnsSuffix
  readonly property string virtualIp: preview && previewActive ? "10.8.0.12" : nx.virtualIp
  readonly property string virtualIp6: preview ? "" : nx.virtualIp6
  readonly property string dns: preview && previewActive ? "10.8.0.1" : nx.dns
  readonly property string routes: preview && previewActive ? "10.8.0.0/24" : nx.routes
  readonly property string routes6: preview ? "" : nx.routes6
  readonly property real throughput: preview && previewActive ? 2048 : nx.throughput
  readonly property bool tunnelAll: preview ? false : nx.tunnelAll
  readonly property bool loginActive: preview ? false : nx.loginActive
  readonly property bool pendingLogin: preview ? false : nx.pendingLogin
  readonly property bool showCancelPending: !preview && installed && !loginActive && !active && (pendingLogin || lastError === "Another NetExtender login is already in progress" || lastError === "NetExtender is still waiting for the verification code")
  readonly property string protocol: preview && previewActive ? "WireGuard" : nx.protocol
  readonly property int connectedSeconds: preview && previewActive ? 754 : nx.connectedSeconds
  readonly property real sentBytes: preview && previewActive ? 1258291 : nx.sentBytes
  readonly property real recvBytes: preview && previewActive ? 8847360 : nx.recvBytes
  readonly property string lastError: preview ? "" : nx.lastError
  readonly property bool changesLocked: !preview && nx.connected
  readonly property string errorText: {
    var key = Model.errorKey(lastError)
    if (lastError !== "") {
      if (showServiceStopped && key === "error.stopped") return ""
      if (key !== "") return strings.t(key)
      return Model.plainText(lastError, 200)
    }
    if (!preview && nx.cliVersionMismatch && nx.cliVersion !== "")
      return strings.t("warning.cliVersion").arg(nx.cliVersion)
    return ""
  }
  readonly property var previewProfiles: [
    { name: "office", server: "vpn.example.test", username: "ada", domain: "Example", protocol: "Auto", safe: true }
  ]
  readonly property color barIconColor: barForeground
  readonly property color iconColor: active ? foreground : dim
  readonly property bool headerHasCursor: cursorActive && focusSection === "header" && installed
  readonly property string toggleHint: active ? strings.t("toggle.disconnect") : strings.t("toggle.connect")
  readonly property string heroMeta: {
    if (!preview && !nx.statusReady) return strings.t("meta.checking")
    if (!preview && !nx.statusOk) return strings.t("error.status")
    if (!installed) return strings.t("meta.missing")
    if (!service) return strings.t("meta.stopped")
    if (nx.connecting && !preview) return strings.t("meta.connecting")
    if (active && connection !== "") return strings.t("meta.connectedTo").arg(connection)
    return active ? strings.t("meta.connected") : strings.t("meta.disconnected")
  }
  readonly property string tooltipText: {
    if (!preview && !nx.statusReady) return strings.t("title")
    if (!preview && !nx.statusOk) return strings.t("error.status")
    if (!installed) return strings.t("tooltip.missing")
    return Model.tooltip({
      installed: installed,
      connected: active,
      connection: connection,
      virtualIp: virtualIp
    }, strings.t("tooltip.connected"), strings.t("tooltip.disconnected"))
  }

  function cursorOrder() {
    if (!installed) return []
    var order = ["header"]
    order.push("add")
    if (profiles.length > 0) {
      order.push("profiles")
      order.push("actions")
    }
    return order
  }

  function ensureCursor() {
    if (formOpen) return
    if (profiles.length === 0) {
      if (focusSection === "profiles" || focusSection === "actions") focusSection = "add"
      profileIndex = 0
    } else {
      if (profileIndex >= profiles.length) profileIndex = Math.max(0, profiles.length - 1)
      if (profileIndex < 0) profileIndex = 0
    }
    if (manageIndex < 0) manageIndex = 0
    if (manageIndex >= manageTargets.length) manageIndex = manageTargets.length - 1
    if (!active && focusSection === "details") focusSection = "header"
    if (page === "manage") focusSection = "manage"
    if (actionFocus === "forget") {
      const profile = selectedProfile()
      if (!profile || profile.passwordSaved !== true) actionFocus = "edit"
    }
  }

  function moveCursor(dx, dy) {
    if (!installed || formOpen) return
    cursorActive = true
    ensureCursor()
    if (page === "manage") {
      focusSection = "manage"
      if (dy === 0) return
      manageIndex = Math.max(0, Math.min(manageTargets.length - 1, manageIndex + dy))
      scrollCursorIntoView()
      return
    }
    if (dx !== 0) {
      if (focusSection === "actions") {
        const saved = selectedProfile() && selectedProfile().passwordSaved === true
        if (dx > 0) {
          if (actionFocus === "forget") actionFocus = "edit"
          else if (actionFocus === "edit") actionFocus = "delete"
        } else if (dx < 0) {
          if (actionFocus === "delete") actionFocus = "edit"
          else if (actionFocus === "edit" && saved) actionFocus = "forget"
        }
        return
      }
      if (focusSection === "header" && dx < 0) {
        focusSection = "settings"
        return
      }
      if (focusSection === "settings" && dx > 0) {
        focusSection = "header"
        return
      }
      if (focusSection === "settings" && dx < 0 && active) {
        focusSection = "details"
        return
      }
      if (focusSection === "details" && dx > 0) {
        focusSection = "settings"
        return
      }
      return
    }
    if (dy === 0) return
    if (focusSection === "settings" || focusSection === "details") focusSection = "header"
    if (focusSection === "profiles") {
      if (dy < 0 && profileIndex === 0) {
        focusSection = "add"
        scrollCursorIntoView()
        return
      }
      if (dy > 0 && profileIndex >= profiles.length - 1) {
        focusSection = "actions"
        actionFocus = "edit"
        scrollCursorIntoView()
        return
      }
      profileIndex = Math.max(0, Math.min(profiles.length - 1, profileIndex + dy))
      scrollCursorIntoView()
      return
    }
    var order = cursorOrder()
    var current = order.indexOf(focusSection)
    if (current < 0) current = 0
    var next = Math.max(0, Math.min(order.length - 1, current + dy))
    focusSection = order[next]
    if (focusSection === "profiles" && order[current] !== "actions") profileIndex = dy > 0 ? 0 : Math.max(0, profiles.length - 1)
    if (focusSection === "actions") actionFocus = "edit"
    scrollCursorIntoView()
  }

  function setHeaderCursor() {
    cursorActive = true
    focusSection = "header"
    if (panelFlick) panelFlick.contentY = 0
  }

  function requestDelete() {
    var profile = selectedProfile()
    if (!profile) return
    if (changesLocked) {
      nx.showActionError("Disconnect NetExtender before changing a connection")
      return
    }
    if (!deleteArmed) {
      deleteArmed = true
      return
    }
    deleteArmed = false
    nx.deleteProfile(profile.name)
  }

  function activateCursor() {
    if (!installed) return
    if (formOpen) {
      submitForm()
      return
    }
    ensureCursor()
    if (page === "manage") {
      openPage(manageTargets[manageIndex])
      return
    }
    if (focusSection === "settings") openManageMenu()
    else if (focusSection === "header") toggleVpn()
    else if (focusSection === "details") detailsOpen = !detailsOpen
    else if (focusSection === "profiles") connectSelected()
    else if (focusSection === "actions" && actionFocus === "delete") requestDelete()
    else if (focusSection === "actions" && actionFocus === "forget") forgetSelectedPassword()
    else if (focusSection === "actions") openEdit()
    else if (focusSection === "add") openForm()
  }

  function openForm() {
    if (!installed) {
      nx.showActionError("NetExtender is not installed")
      return
    }
    if (changesLocked) {
      nx.showActionError("Disconnect NetExtender before adding a connection")
      return
    }
    formMode = "add"
    page = "main"
    formOpen = true
    formName = ""
    formServer = ""
    formUsername = ""
    formDomain = ""
    formPassword = ""
    formPasswordSaved = false
    formProtocol = "Auto"
    cursorActive = false
    nx.clearActionError()
    Qt.callLater(function() {
      if (loadedPanel && loadedPanel.nameField)
        loadedPanel.nameField.forceActiveFocus()
    })
  }

  function openEdit() {
    var profile = selectedProfile()
    if (!profile) return
    if (changesLocked) {
      nx.showActionError("Disconnect NetExtender before changing a connection")
      return
    }
    formMode = "edit"
    page = "main"
    formOpen = true
    formName = String(profile.name || "")
    formServer = String(profile.server || "")
    formUsername = String(profile.username || "")
    formDomain = String(profile.domain || "")
    formPassword = ""
    formPasswordSaved = profile.passwordSaved === true
    formProtocol = String(profile.protocol || "Auto")
    if (formProtocol === "auto") formProtocol = "Auto"
    cursorActive = false
    nx.clearActionError()
    Qt.callLater(function() {
      if (loadedPanel && loadedPanel.serverField)
        loadedPanel.serverField.forceActiveFocus()
    })
  }

  function openManageMenu() {
    if (!installed || formOpen || loginActive) return
    page = "manage"
    formOpen = false
    deleteArmed = false
    cursorActive = true
    focusSection = "manage"
    manageFieldActive = false
    certPassword = ""
    pendingCertPath = ""
    proxyPassword = ""
    nx.actionStatus = ""
    nx.exportedPath = ""
    nx.clearActionError()
    nx.refreshManage()
    if (panelFlick) panelFlick.contentY = 0
    Qt.callLater(function() { if (loadedPanel) loadedPanel.forceActiveFocus() })
  }

  function openPage(next) {
    page = next
    formOpen = false
    deleteArmed = false
    cursorActive = false
    nx.actionStatus = ""
    nx.exportedPath = ""
    nx.clearActionError()
    nx.refreshManage()
    if (next === "settings" || next === "proxy") loadManageFields()
  }

  function loadManageFields() {
    var settings = nx.manageSettings || ({})
    settingsMtu = parseInt(String(settings.mtu || 1420), 10) || 1420
    settingsTls = settings.forceTls12Only === true
    settingsUpgrade = settings.disableAutoUpgrade === true
    settingsBrowser = normalizeBrowserChoice(settings.browser)
    var proxy = settings.proxy || ({})
    proxyEnabled = proxy.enabled === true
    proxyServer = proxy.server ? (String(proxy.server) + (proxy.port ? (":" + proxy.port) : "")) : ""
    proxyUser = String(proxy.username || "")
    proxyBypass = String(proxy.bypass || "")
    proxyPassword = ""
  }

  function syncManageFocus() {
    var content = loadedPanel
    manageFieldActive = !!(content && (
      (content.certPathField && content.certPathField.activeFocus)
      || (content.certPasswordField && content.certPasswordField.activeFocus)
      || (content.settingsMtuField && content.settingsMtuField.activeFocus)
      || (content.proxyServerField && content.proxyServerField.activeFocus)
      || (content.proxyUserField && content.proxyUserField.activeFocus)
      || (content.proxyPasswordField && content.proxyPasswordField.activeFocus)
      || (content.proxyBypassField && content.proxyBypassField.activeFocus)
    ))
  }

  function closePage() {
    manageFieldActive = false
    deleteArmed = false
    certPassword = ""
    pendingCertPath = ""
    proxyPassword = ""
    nx.actionStatus = ""
    nx.exportedPath = ""
    if (page !== "manage" && manageTargets.indexOf(page) >= 0) {
      openManageMenu()
      return
    }
    page = "main"
    focusSection = "settings"
    cursorActive = true
    Qt.callLater(function() { if (loadedPanel) loadedPanel.forceActiveFocus() })
  }

  function closeForm() {
    formOpen = false
    formPassword = ""
    formPasswordSaved = false
    Qt.callLater(function() { if (loadedPanel) loadedPanel.forceActiveFocus() })
  }

  function dismissForm() {
    if (nx.adding) nx.cancelAdd()
    if (nx.managing) nx.cancelManage()
    nx.clearActionError()
    closeForm()
  }

  function submitForm() {
    if (nx.adding || nx.managing) return
    var fields = {
      name: formName,
      server: formServer,
      username: formUsername,
      domain: formDomain,
      protocol: formProtocol,
      password: formPassword
    }
    if (formMode === "edit") nx.editProfile(fields)
    else nx.addProfile(fields)
  }

  function submitLogin() {
    if (!nx.loginActive) return
    nx.answerLogin(loginAnswer)
    loginAnswer = ""
  }

  function moveLoginChoice(dy) {
    var count = nx.loginChoices.length
    if (count <= 0) return
    loginChoiceIndex = Math.max(0, Math.min(count - 1, loginChoiceIndex + dy))
  }

  function activateLoginChoice() {
    var choice = nx.loginChoices[loginChoiceIndex]
    if (!choice) return
    nx.answerLogin(String(choice.id))
  }

  function answerLoginChoiceKey(text) {
    var key = String(text || "")
    if (key === "") return
    for (let i = 0; i < nx.loginChoices.length; i++) {
      const choice = nx.loginChoices[i]
      if (choice && String(choice.id).toLowerCase() === key.toLowerCase()) {
        nx.answerLogin(String(choice.id))
        return
      }
    }
  }

  function forgetSelectedPassword() {
    var profile = selectedProfile()
    if (!profile || profile.passwordSaved !== true) return
    nx.forgetPassword(profile.name)
  }

  function loginMessage() {
    if (nx.loginInfo === "browser") return strings.t("login.browser")
    if (nx.loginInfo === "qr") return strings.t("login.qr")
    if (nx.loginInfo === "notice") return strings.t("login.notice")
    if (nx.loginKind === "password") return strings.t("login.password")
    if (nx.loginKind === "passcode") return strings.t("login.passcode")
    if (nx.loginKind === "pin") return strings.t("login.pin")
    if (nx.loginKind === "username") return strings.t("login.username")
    if (nx.loginKind === "domainChoice") return strings.t("login.domainChoice")
    if (nx.loginKind === "domain") return strings.t("login.domain")
    if (nx.loginKind === "cert") return strings.t("login.cert")
    if (nx.loginKind === "choice") return strings.t("login.choice")
    if (nx.loginPrompt !== "") return nx.loginPrompt
    return strings.t("login.waiting")
  }

  function choiceLabel(choice) {
    var label = String((choice && choice.label) || "")
    var lower = label.toLowerCase()
    if (lower === "accept" || lower === "trust") return strings.t("login.accept")
    if (lower === "decline") return strings.t("login.decline")
    if (lower === "quit" || lower === "exit") return strings.t("login.quit")
    if (lower === "yes") return strings.t("login.yes")
    if (lower === "no") return strings.t("login.no")
    if (lower.indexOf("input passcode") >= 0) return strings.t("login.passcode")
    if (lower.indexOf("change method") >= 0) return strings.t("login.changeMethod")
    if (lower.indexOf("refresh qr") >= 0) return strings.t("login.refreshQr")
    if (lower.indexOf("view certificate") >= 0) return strings.t("login.viewCert")
    if (lower.indexOf("backup") >= 0) return strings.t("login.backup")
    if (lower.indexOf("short message") >= 0) return strings.t("login.sms")
    if (lower.indexOf("email") >= 0) return strings.t("login.email")
    return Model.plainText(label, 40)
  }

  function certFieldLabel(rawKey) {
    var low = String(rawKey || "").toLowerCase()
    if (low === "subject" || low === "certificate issue to") return strings.t("cert.subject")
    if (low === "issuer" || low === "certificate issue by") return strings.t("cert.issuer")
    if (low === "serial number") return strings.t("cert.serial")
    if (low === "not before") return strings.t("cert.notBefore")
    if (low === "not after") return strings.t("cert.notAfter")
    return Model.plainText(rawKey, 40)
  }

  function normalizeBrowserChoice(value) {
    var low = String(value || "").trim().toLowerCase()
    if (low === "" || low === "default" || low === "default browser" || low === "0") return "default"
    if (low === "firefox" || low === "1") return "firefox"
    if (low === "chrome" || low === "google chrome" || low === "2") return "chrome"
    if (low === "brave" || low === "3") return "brave"
    if (low === "edge" || low === "microsoft edge" || low === "4") return "edge"
    if (low === "opera" || low === "5") return "opera"
    return "default"
  }

  function isDeclineChoice(choice) {
    var id = String((choice && choice.id) || "").toLowerCase()
    var label = String((choice && choice.label) || "").toLowerCase()
    return id === "q" || id === "d" || id === "e" || id === "n"
      || label === "quit" || label === "exit" || label === "decline" || label === "no"
  }

  function throughputText() {
    return strings.t("status.throughputValue").arg(Model.formatBytes(root.throughput, Commons.I18n.formatNumber))
  }

  function trafficText() {
    return strings.t("status.trafficValue")
      .arg(Model.formatBytes(root.sentBytes, Commons.I18n.formatNumber))
      .arg(Model.formatBytes(root.recvBytes, Commons.I18n.formatNumber))
  }

  function selectedProfile() {
    if (profiles.length === 0) return null
    return profiles[Math.max(0, Math.min(profileIndex, profiles.length - 1))]
  }

  function connectSelected() {
    if (changesLocked) return
    var profile = selectedProfile()
    if (!profile) {
      openForm()
      return
    }
    if (profile.safe === false) {
      nx.showActionError(strings.t("error.unsafe"))
      return
    }
    if (!opened) open()
    nx.connectProfile(profile.name)
  }

  function toggleVpn() {
    if (!installed) return
    if (nx.loginActive || nx.connecting) {
      nx.cancelLogin()
      return
    }
    if (busy) return
    if (active) {
      nx.disconnectVpn()
      return
    }
    if (profiles.length === 1 && profiles[0] && profiles[0].safe !== false) {
      if (!opened) open()
      nx.connectProfile(profiles[0].name)
      return
    }
    if (!opened) open()
    else if (profiles.length > 0) {
      cursorActive = true
      focusSection = "profiles"
      profileIndex = 0
    } else {
      openForm()
    }
  }

  function scrollItemIntoView(item) {
    if (!panelFlick || !item) return
    Qt.callLater(function() {
      if (!item) return
      var margin = Style.space(6)
      var point = item.mapToItem(panelFlick.contentItem, 0, 0)
      var top = point.y
      var bottom = top + item.height
      var viewTop = panelFlick.contentY
      var viewBottom = viewTop + panelFlick.height
      var maxY = Math.max(0, panelFlick.contentHeight - panelFlick.height)
      if (top < viewTop + margin) panelFlick.contentY = Math.max(0, top - margin)
      else if (bottom > viewBottom - margin) panelFlick.contentY = Math.min(maxY, bottom + margin - panelFlick.height)
    })
  }

  function scrollCursorIntoView() {
    if (focusSection === "profiles" && profileColumn && profileIndex >= 0 && profileIndex < profileColumn.children.length) {
      scrollItemIntoView(profileColumn.children[profileIndex])
    } else if (focusSection === "actions" && profileColumn && profileIndex >= 0 && profileIndex < profileColumn.children.length) {
      scrollItemIntoView(profileColumn.children[profileIndex])
    } else if (focusSection === "add") {
      scrollItemIntoView(addButton)
    } else if (page === "manage" && manageColumn && manageIndex >= 0 && manageIndex < manageColumn.children.length) {
      scrollItemIntoView(manageColumn.children[manageIndex])
    }
  }

  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  onOpenedChanged: if (opened) {
    cursorActive = false
    focusSection = "header"
    profileIndex = 0
    manageIndex = 0
    actionFocus = "edit"
    detailsOpen = false
    deleteArmed = false
    cancelPendingArmed = false
    copiedKey = ""
    _pendingCopyKey = ""
    copyFeedbackTimer.stop()
    if (panelFlick) panelFlick.contentY = 0
    if (!nx.connecting && !nx.loginActive) nx.clearActionError()
    nx.panelOpen = true
    nx.refresh()
    if (root.installed) nx.refreshManage()
    Qt.callLater(function() { if (loadedPanel) loadedPanel.forceActiveFocus() })
  } else {
    nx.panelOpen = false
    if (nx.adding) nx.cancelAdd()
    if (nx.managing) nx.cancelManage()
    if (nx.loginActive || nx.connecting) nx.cancelLogin()
    formOpen = false
    formPassword = ""
    cancelPendingArmed = false
    page = "main"
    detailsOpen = false
    copiedKey = ""
    _pendingCopyKey = ""
    copyFeedbackTimer.stop()
  }
  onProfileIndexChanged: {
    deleteArmed = false
    scrollCursorIntoView()
  }

  Service {
    id: nx
    settings: root.settings
    panelOpen: root.opened
  }

  Timer {
    id: copyFeedbackTimer
    interval: 2000
    repeat: false
    onTriggered: root.copiedKey = ""
  }

  Connections {
    target: nx
    function onCopied(ok) {
      if (ok) {
        root.copiedKey = root._pendingCopyKey
        root._pendingCopyKey = ""
        copyFeedbackTimer.restart()
      } else {
        root.copiedKey = ""
        root._pendingCopyKey = ""
        copyFeedbackTimer.stop()
        nx.showActionError(strings.t("error.copy"))
      }
    }
    function onInstalledChanged() {
      root.copiedKey = ""
      root._pendingCopyKey = ""
      copyFeedbackTimer.stop()
      if (!nx.installed && !root.preview) {
        root.formOpen = false
        root.page = "main"
        root.detailsOpen = false
        root.cursorActive = false
      }
    }
    function onProfilesChanged() { root.ensureCursor() }
    function onAddFinished(ok) {
      if (ok) {
        root.formName = ""
        root.formServer = ""
        root.formUsername = ""
        root.formDomain = ""
        root.formPassword = ""
        root.formProtocol = "Auto"
        root.closeForm()
      } else {
        Qt.callLater(function() {
          if (root.formError) root.scrollItemIntoView(root.formError)
        })
      }
    }
    function onAddPromptActiveChanged() {
      if (nx.addPromptActive) {
        Qt.callLater(function() {
          if (root.addCertPrompt) root.scrollItemIntoView(root.addCertPrompt)
        })
      }
    }
    function onManageFinished(ok, kind) {
      if (ok && kind === "edit") root.closeForm()
      if (ok && (kind === "settings" || kind === "proxy")) root.loadManageFields()
      if (ok && kind === "cert-add") {
        root.certPassword = ""
        root.pendingCertPath = ""
      }
    }
    function onLoginActiveChanged() {
      root.cancelPendingArmed = false
      if (nx.loginActive && !root.opened) root.open()
      if (nx.loginActive) {
        root.page = "main"
        root.formOpen = false
        root.loginChoiceIndex = 0
        Qt.callLater(function() {
          if (root.loadedPanel && root.loadedPanel.loginField)
            root.loadedPanel.loginField.forceActiveFocus()
        })
      } else {
        root.loginAnswer = ""
      }
    }
    function onPendingLoginChanged() {
      if (!nx.pendingLogin) root.cancelPendingArmed = false
    }
    function onLoginChoicesChanged() {
      root.loginChoiceIndex = 0
    }
    function onManageSettingsChanged() {
      if (root.page === "settings" || root.page === "proxy") root.loadManageFields()
    }
    function onCertificateChosen(path) {
      root.pendingCertPath = String(path || "")
    }
  }

  Commons.ShellIpc {
    target: root.ipcTarget
    function open(): void { root.open() }
    function close(): void { root.close() }
    function show(): void { root.open() }
    function hide(): void { root.close() }
    function toggle(): void { root.toggle() }
    function refresh(): string { nx.refresh(); return "ok" }
    function connectVpn(): string {
      if (root.active) return "ok"
      if (!root.installed || nx.busy) return "busy"
      if (root.profiles.length === 1 && root.profiles[0] && root.profiles[0].safe !== false) {
        if (!root.opened) root.open()
        nx.connectProfile(root.profiles[0].name)
        return "ok"
      }
      root.open()
      return "ok"
    }
    function disconnectVpn(): string { nx.disconnectVpn(); return "ok" }
    function status(): string { return nx.statusText }
    function addForm(): string {
      root.open()
      if (!root.installed) {
        nx.showActionError("NetExtender is not installed")
        return "not_installed"
      }
      root.openForm()
      return "ok"
    }
  }

  BarIconButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    tooltipText: root.tooltipText
    iconComponent: Component {
      Item {
        Text {
          anchors.centerIn: parent
          textFormat: Text.PlainText
          text: root.active ? "󰯄" : "󰯅"
          color: root.barIconColor
          font.family: root.fontFamily
          font.pixelSize: button.iconSize
        }
      }
    }
    onPressed: function(buttonCode) {
      if (buttonCode === Qt.RightButton) root.toggleVpn()
      else if (buttonCode === Qt.MiddleButton) nx.refresh()
      else root.toggle()
    }
  }

  KeyboardPanel {
    id: panel
    anchorItem: button
    owner: root
    bar: root.bar
    open: root.opened
    focusTarget: root.loadedPanel
    contentWidth: panel.fittedContentWidth(Style.space(420))
    contentHeight: panel.fittedContentHeight(panel.loadedContentHeight)

    content: PanelKeyCatcher {
      id: keyCatcher
      property alias panelFlick: panelFlick
      property alias profileColumn: profileColumn
      property alias manageColumn: manageColumn
      property alias nameField: nameField
      property alias serverField: serverField
      property alias passwordField: passwordField
      property alias addButton: addButton
      property alias addCertPrompt: addCertPrompt
      property alias formError: formError
      property alias loginField: loginField
      property alias certPathField: certPathField
      property alias certPasswordField: certPasswordField
      property alias settingsMtuField: settingsMtuField
      property alias proxyServerField: proxyServerField
      property alias proxyUserField: proxyUserField
      property alias proxyPasswordField: proxyPasswordField
      property alias proxyBypassField: proxyBypassField
      implicitHeight: column.implicitHeight
      anchors.fill: parent
      blocked: root.formOpen || (root.loginActive && nx.loginChoices.length === 0) || root.manageFieldActive
      onMoveRequested: function(dx, dy) {
        if (root.formOpen) return
        if (root.loginActive) {
          if (nx.loginChoices.length > 0 && dy !== 0) root.moveLoginChoice(dy)
          return
        }
        if (root.page !== "main" && root.page !== "manage") return
        if (root.page === "manage") {
          if (!root.cursorActive) { root.cursorActive = true; root.focusSection = "manage"; return }
          root.moveCursor(dx, dy)
          return
        }
        if (!root.cursorActive) { root.cursorActive = true; return }
        root.moveCursor(dx, dy)
      }
      onActivateRequested: {
        if (root.loginActive && nx.loginChoices.length > 0) {
          root.activateLoginChoice()
          return
        }
        if (root.cursorActive || root.formOpen || root.page === "manage") root.activateCursor()
      }
      onTextKey: function(text) {
        if (root.loginActive && nx.loginChoices.length > 0) root.answerLoginChoiceKey(text)
      }
      onCloseRequested: {
        if (root.loginActive || nx.connecting) nx.cancelLogin()
        else if (root.formOpen) root.dismissForm()
        else if (root.page !== "main") root.closePage()
        else root.close()
      }
      onTabRequested: function(direction) { if (!root.formOpen && !root.loginActive && root.page === "main") root.switchPanel(direction) }
      Flickable {
        id: panelFlick
        anchors.fill: parent
        contentWidth: width
        contentHeight: column.implicitHeight
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        flickableDirection: Flickable.VerticalFlick
        interactive: contentHeight > height
        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

        Column {
          id: column
          width: panelFlick.width
          spacing: Style.space(12)

          Item {
            id: header
            width: parent.width
            implicitHeight: hero.implicitHeight
            readonly property bool ringVisible: root.headerHasCursor
            readonly property bool settingsRing: root.settingsHasCursor
            readonly property bool detailsRing: root.detailsHasCursor
            function focusHero() { root.setHeaderCursor() }
            function focusSettings() {
              root.cursorActive = true
              root.focusSection = "settings"
            }
            function focusDetails() {
              root.cursorActive = true
              root.focusSection = "details"
            }

            PanelHero {
              id: hero
              width: parent.width
              title: strings.t("title")
              meta: root.heroMeta
              foreground: root.foreground
              fontFamily: root.fontFamily
              iconOpacity: root.active ? 1.0 : 0.5
              iconComponent: Component {
                Text {
                  textFormat: Text.PlainText
                  text: root.active ? "󰯄" : "󰯅"
                  color: root.iconColor
                  font.family: root.fontFamily
                  font.pixelSize: root.styleFont.display
                }
              }
              trailingControl: Component {
                Row {
                  spacing: Style.space(8)

                  Button {
                    id: detailsButton
                    visible: root.active && root.page === "main" && !root.loginActive
                    anchors.verticalCenter: parent.verticalCenter
                    iconText: root.detailsOpen ? "󰅃" : "󰅀"
                    tooltipText: root.detailsOpen ? strings.t("status.hideDetails") : strings.t("status.details")
                    foreground: root.foreground
                    fontFamily: root.fontFamily
                    hasCursor: header.detailsRing
                    onHovered: function(on) { if (on) header.focusDetails() }
                    onClicked: root.detailsOpen = !root.detailsOpen
                  }

                  Button {
                    id: settingsButton
                    visible: root.installed
                    anchors.verticalCenter: parent.verticalCenter
                    iconText: "󰒓"
                    tooltipText: strings.t("action.settings")
                    foreground: root.foreground
                    fontFamily: root.fontFamily
                    enabled: root.installed && !root.formOpen && !root.loginActive
                    opacity: enabled ? 1 : 0.45
                    hasCursor: header.settingsRing
                    onHovered: function(on) { if (on) header.focusSettings() }
                    onClicked: {
                      if (root.page === "manage") root.closePage()
                      else root.openManageMenu()
                    }
                  }

                  ToggleSwitch {
                    id: powerSwitch
                    visible: root.installed
                    anchors.verticalCenter: parent.verticalCenter
                    checked: root.active
                    busy: root.busy
                    hasCursor: header.ringVisible
                    foreground: hero.foreground
                    onHovered: function(on) { if (on) header.focusHero() }
                    onToggled: root.toggleVpn()

                    PanelToolTip {
                      visible: powerSwitch.containsMouse
                      text: root.toggleHint
                      fontFamily: hero.fontFamily
                    }
                  }
                }
              }
            }
          }

          Column {
            visible: root.active && root.page === "main" && !root.loginActive
            width: parent.width
            spacing: root.styleSpacing.labelGap
            InfoPair { label: strings.t("status.address"); value: root.virtualIp !== "" ? root.virtualIp : root.server }
            InfoPair { visible: root.dnsSuffix !== ""; label: strings.t("status.dnsSuffix"); value: root.dnsSuffix }
            InfoPair { visible: root.connectedSeconds > 0; label: strings.t("status.duration"); value: Model.formatDuration(root.connectedSeconds, Commons.I18n.formatNumber) }
            InfoPair {
              visible: root.sentBytes > 0 || root.recvBytes > 0
              label: strings.t("status.traffic")
              value: root.trafficText()
            }

            Column {
              visible: root.detailsOpen
              width: parent.width
              spacing: root.styleSpacing.labelGap
              InfoPair { label: strings.t("status.server"); value: root.server !== "" ? root.server : root.connection }
              InfoPair { visible: root.protocol !== ""; label: strings.t("status.protocol"); value: root.protocol }
              InfoPair { visible: root.virtualIp6 !== ""; label: strings.t("status.address6"); value: root.virtualIp6 }
              InfoPair { visible: root.dns !== ""; label: strings.t("status.dns"); value: root.dns }
              InfoPair { visible: root.routes !== ""; label: strings.t("status.routes"); value: root.routes.split(",").join(", ") }
              InfoPair { visible: root.routes6 !== ""; label: strings.t("status.routes6"); value: root.routes6.split(",").join(", ") }
              InfoPair { visible: root.throughput > 0; label: strings.t("status.throughput"); value: root.throughputText() }
              InfoPair { visible: root.active; label: strings.t("status.tunnel"); value: root.tunnelAll ? strings.t("status.tunnelAll") : strings.t("status.tunnelSplit") }
            }
          }

          PanelSeparator {
            visible: root.page === "main" && !root.loginActive && (root.installed || (!root.preview && nx.statusReady && nx.statusOk))
            foreground: root.foreground
          }

          Column {
            visible: !root.installed && !root.preview && nx.statusReady && nx.statusOk && root.page === "main" && !root.loginActive
            width: parent.width
            spacing: Style.space(8)

            Text {
              width: parent.width
              textFormat: Text.PlainText
              text: strings.t("missing.title")
              color: root.foreground
              font.family: root.fontFamily
              font.pixelSize: root.styleFont.body
              horizontalAlignment: Text.AlignHCenter
              wrapMode: Text.WordWrap
            }

            Text {
              width: parent.width
              textFormat: Text.PlainText
              text: strings.t("missing.help")
              color: root.dim
              font.family: root.fontFamily
              font.pixelSize: root.styleFont.caption
              horizontalAlignment: Text.AlignHCenter
              wrapMode: Text.WordWrap
            }

            CommandCopyBox {
              command: root.installCommand
              copyKey: "install"
            }

            Button {
              anchors.horizontalCenter: parent.horizontalCenter
              text: strings.t("hint.refresh")
              foreground: root.foreground
              fontFamily: root.fontFamily
              enabled: !nx.refreshing
              onClicked: nx.refresh()
            }
          }

          Column {
            visible: root.showServiceStopped
            width: parent.width
            spacing: Style.space(8)

            Text {
              width: parent.width
              textFormat: Text.PlainText
              text: strings.t("stopped.title")
              color: root.foreground
              font.family: root.fontFamily
              font.pixelSize: root.styleFont.body
              horizontalAlignment: Text.AlignHCenter
              wrapMode: Text.WordWrap
            }

            Text {
              width: parent.width
              textFormat: Text.PlainText
              text: strings.t("stopped.help")
              color: root.dim
              font.family: root.fontFamily
              font.pixelSize: root.styleFont.caption
              horizontalAlignment: Text.AlignHCenter
              wrapMode: Text.WordWrap
            }

            CommandCopyBox {
              command: root.startServiceCommand
              copyKey: "service"
            }

            Button {
              anchors.horizontalCenter: parent.horizontalCenter
              text: strings.t("hint.refresh")
              foreground: root.foreground
              fontFamily: root.fontFamily
              enabled: !nx.refreshing
              onClicked: nx.refresh()
            }
          }

          Column {
            visible: root.installed && root.page === "main" && !root.loginActive && !root.formOpen
            width: parent.width
            spacing: Style.space(10)

            Item {
              width: parent.width
              height: Math.max(profilesHeader.implicitHeight, addButton.implicitHeight)

              PanelSectionHeader {
                id: profilesHeader
                anchors.left: parent.left
                anchors.verticalCenter: parent.verticalCenter
                text: strings.t("profiles")
                foreground: root.foreground
                fontFamily: root.fontFamily
              }

              Button {
                id: lockedInfo
                visible: root.changesLocked
                anchors.left: profilesHeader.right
                anchors.leftMargin: Style.space(4)
                anchors.verticalCenter: parent.verticalCenter
                iconText: "󰋽"
                tooltipText: strings.t("profiles.locked")
                foreground: root.dim
                fontFamily: root.fontFamily
              }

              Button {
                id: addButton
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                iconText: "󰐕"
                tooltipText: strings.t("action.add")
                foreground: root.foreground
                fontFamily: root.fontFamily
                enabled: !root.changesLocked
                opacity: root.changesLocked ? 0.45 : 1
                hasCursor: root.cursorActive && root.focusSection === "add"
                onHovered: function(on) {
                  if (!on) return
                  root.cursorActive = true
                  root.focusSection = "add"
                }
                onClicked: root.openForm()
              }
            }

            Text {
              visible: root.profiles.length === 0
              width: parent.width
              textFormat: Text.PlainText
              text: strings.t("profiles.empty")
              color: root.dim
              font.family: root.fontFamily
              font.pixelSize: root.styleFont.body
              horizontalAlignment: Text.AlignHCenter
            }

            Text {
              visible: root.profiles.length === 0 && !root.formOpen
              width: parent.width
              textFormat: Text.PlainText
              text: strings.t("profiles.help")
              color: root.dim
              font.family: root.fontFamily
              font.pixelSize: root.styleFont.caption
              wrapMode: Text.WordWrap
              horizontalAlignment: Text.AlignHCenter
            }

            Column {
              id: profileColumn
              visible: root.profiles.length > 0
              width: parent.width
              spacing: Style.space(6)

              Repeater {
                model: root.profiles
                ProfileRow {
                  required property var modelData
                  required property int index
                  width: profileColumn.width
                  profile: modelData
                  rowIndex: index
                }
              }
            }
          }

          Column {
            visible: root.loginActive
            width: parent.width
            spacing: Style.space(8)

            PanelSectionHeader {
              text: strings.t("login.title")
              foreground: root.foreground
              fontFamily: root.fontFamily
            }

            Text {
              width: parent.width
              visible: nx.loginInfo !== "" || nx.loginPrompt !== ""
              textFormat: Text.PlainText
              text: root.loginMessage()
              color: root.foreground
              font.family: root.fontFamily
              font.pixelSize: root.styleFont.bodySmall
              wrapMode: Text.WordWrap
            }

            PromptDetailCard {
              visible: nx.loginDetail !== ""
              detail: nx.loginDetail
              copyKeyPrefix: "login-fp"
            }

            TextField {
              id: loginField
              visible: nx.loginKind !== "" && nx.loginChoices.length === 0
              width: parent.width
              text: root.loginAnswer
              password: nx.loginSecret
              placeholderText: strings.t("login.answer")
              foreground: root.foreground
              font.family: root.fontFamily
              onTextChanged: root.loginAnswer = text
              Keys.onReturnPressed: root.submitLogin()
              Keys.onEscapePressed: nx.cancelLogin()
            }

            Column {
              visible: nx.loginChoices.length > 0
              width: parent.width
              spacing: Style.space(6)
              Repeater {
                model: nx.loginChoices
                ChoiceRow {
                  required property var modelData
                  required property int index
                  width: parent.width
                  keyText: String(modelData.id)
                  label: root.choiceLabel(modelData)
                  isDecline: root.isDeclineChoice(modelData)
                  hasCursor: index === root.loginChoiceIndex
                  onHovered: function(on) { if (on) root.loginChoiceIndex = index }
                  onClicked: nx.answerLogin(String(modelData.id))
                }
              }
            }

            Row {
              width: parent.width
              spacing: Style.space(8)
              Button {
                visible: nx.loginKind !== "" && nx.loginChoices.length === 0
                text: strings.t("login.continue")
                selected: true
                foreground: root.foreground
                fontFamily: root.fontFamily
                onClicked: root.submitLogin()
              }
              Button {
                text: strings.t("form.cancel")
                foreground: root.foreground
                fontFamily: root.fontFamily
                onClicked: nx.cancelLogin()
              }
            }
          }

          Column {
            visible: root.formOpen
            width: parent.width
            spacing: Style.space(8)

            PanelSectionHeader {
              text: root.formMode === "edit" ? strings.t("form.editTitle") : strings.t("form.title")
              foreground: root.foreground
              fontFamily: root.fontFamily
            }

            TextField {
              id: nameField
              width: parent.width
              text: root.formName
              placeholderText: strings.t("form.name")
              foreground: root.foreground
              font.family: root.fontFamily
              enabled: !nx.adding && root.formMode !== "edit"
              onTextChanged: root.formName = text
              Keys.onReturnPressed: serverField.forceActiveFocus()
              Keys.onEscapePressed: root.dismissForm()
            }
            TextField {
              id: serverField
              width: parent.width
              text: root.formServer
              placeholderText: strings.t("form.server")
              foreground: root.foreground
              font.family: root.fontFamily
              enabled: !nx.adding
              onTextChanged: root.formServer = text
              Keys.onReturnPressed: usernameField.forceActiveFocus()
              Keys.onEscapePressed: root.dismissForm()
            }
            TextField {
              id: usernameField
              width: parent.width
              text: root.formUsername
              placeholderText: strings.t("form.username")
              foreground: root.foreground
              font.family: root.fontFamily
              enabled: !nx.adding
              onTextChanged: root.formUsername = text
              Keys.onReturnPressed: domainField.forceActiveFocus()
              Keys.onEscapePressed: root.dismissForm()
            }
            TextField {
              id: domainField
              width: parent.width
              text: root.formDomain
              placeholderText: strings.t("form.domain")
              foreground: root.foreground
              font.family: root.fontFamily
              enabled: !nx.adding
              onTextChanged: root.formDomain = text
              Keys.onReturnPressed: passwordField.forceActiveFocus()
              Keys.onEscapePressed: root.dismissForm()
            }
            TextField {
              id: passwordField
              width: parent.width
              text: root.formPassword
              password: true
              placeholderText: root.formMode === "edit" && root.formPasswordSaved ? strings.t("form.passwordKeep") : strings.t("form.password")
              foreground: root.foreground
              font.family: root.fontFamily
              enabled: !nx.adding
              onTextChanged: root.formPassword = text
              Keys.onReturnPressed: root.submitForm()
              Keys.onEscapePressed: root.dismissForm()
            }

            Flow {
              width: parent.width
              spacing: Style.space(6)
              Repeater {
                model: root.protocolChoices
                Button {
                  required property string modelData
                  text: modelData
                  bordered: true
                  selected: root.formProtocol === modelData
                  foreground: root.foreground
                  fontFamily: root.fontFamily
                  enabled: !nx.adding
                  onClicked: root.formProtocol = modelData
                }
              }
            }

            Column {
              id: addCertPrompt
              visible: nx.addPromptActive
              width: parent.width
              spacing: Style.space(8)

              Text {
                width: parent.width
                textFormat: Text.PlainText
                text: strings.t("login.certVerify")
                color: root.foreground
                font.family: root.fontFamily
                font.pixelSize: root.styleFont.bodySmall
                wrapMode: Text.WordWrap
              }

              PromptDetailCard {
                visible: nx.addDetail !== "" || nx.addPromptActive
                detail: nx.addDetail
                copyKeyPrefix: "add-fp"
                warnMissingFingerprint: nx.addPromptActive
              }

              Column {
                visible: nx.addChoices.length > 0
                width: parent.width
                spacing: Style.space(6)
                Repeater {
                  model: nx.addChoices
                  ChoiceRow {
                    required property var modelData
                    width: parent.width
                    keyText: String(modelData.id)
                    label: root.choiceLabel(modelData)
                    isDecline: root.isDeclineChoice(modelData)
                    onClicked: nx.answerAdd(String(modelData.id))
                  }
                }
              }
            }

            Row {
              width: parent.width
              spacing: Style.space(8)
              Button {
                visible: !nx.addPromptActive
                text: (nx.adding || nx.managing) ? strings.t("form.saving") : strings.t("form.save")
                selected: true
                foreground: root.foreground
                fontFamily: root.fontFamily
                enabled: !nx.adding
                onClicked: root.submitForm()
              }
              Button {
                text: strings.t("form.cancel")
                foreground: root.foreground
                fontFamily: root.fontFamily
                onClicked: root.dismissForm()
              }
            }
          }

          Column {
            visible: root.page === "manage" && !root.loginActive
            width: parent.width
            spacing: Style.space(8)

            Button {
              text: strings.t("action.back")
              foreground: root.foreground
              fontFamily: root.fontFamily
              onClicked: root.closePage()
            }

            PanelSectionHeader {
              text: strings.t("action.settings")
              foreground: root.foreground
              fontFamily: root.fontFamily
            }

            Column {
              id: manageColumn
              width: parent.width
              spacing: Style.space(6)
              ManageButton { width: parent.width; label: strings.t("action.certs"); iconGlyph: "󱆈"; target: "certs"; rowIndex: 0 }
              ManageButton { width: parent.width; label: strings.t("action.advanced"); iconGlyph: "󰘮"; target: "settings"; rowIndex: 1 }
              ManageButton { width: parent.width; label: strings.t("action.proxy"); iconGlyph: "󰒍"; target: "proxy"; rowIndex: 2 }
              ManageButton { width: parent.width; label: strings.t("action.logs"); iconGlyph: "󰧭"; target: "logs"; rowIndex: 3 }
            }
          }

          Column {
            visible: root.page !== "main" && root.page !== "manage" && !root.loginActive
            width: parent.width
            spacing: Style.space(8)

            Button {
              text: strings.t("action.back")
              foreground: root.foreground
              fontFamily: root.fontFamily
              onClicked: root.closePage()
            }

            Column {
              visible: root.page === "certs"
              width: parent.width
              spacing: Style.space(8)
              PanelSectionHeader {
                text: strings.t("action.certs")
                foreground: root.foreground
                fontFamily: root.fontFamily
              }
              Text {
                visible: nx.certificates.length === 0
                width: parent.width
                textFormat: Text.PlainText
                text: strings.t("certs.empty")
                color: root.dim
                font.family: root.fontFamily
                font.pixelSize: root.styleFont.body
              }
              Repeater {
                model: nx.certificates
                CursorSurface {
                  id: certRow
                  required property var modelData
                  width: parent.width
                  foreground: root.foreground
                  implicitHeight: certBody.implicitHeight + Style.space(16)
                  Column {
                    id: certBody
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    anchors.leftMargin: Style.space(10)
                    anchors.rightMargin: Style.space(10)
                    spacing: Style.space(4)
                    Text {
                      width: parent.width
                      textFormat: Text.PlainText
                      text: Model.plainText(certRow.modelData.subject || certRow.modelData.id, 80)
                      color: root.foreground
                      font.family: root.fontFamily
                      font.pixelSize: root.styleFont.body
                      elide: Text.ElideRight
                    }
                    Text {
                      width: parent.width
                      textFormat: Text.PlainText
                      text: strings.t("certs.meta").arg(Model.plainText(certRow.modelData.issuer || "", 60)).arg(Model.plainText(certRow.modelData.expires || "", 40))
                      color: root.dim
                      font.family: root.fontFamily
                      font.pixelSize: root.styleFont.caption
                      elide: Text.ElideRight
                    }
                    Button {
                      text: strings.t("action.delete")
                      foreground: root.foreground
                      fontFamily: root.fontFamily
                      enabled: !root.changesLocked && !nx.managing
                      opacity: root.changesLocked ? 0.45 : 1
                      onClicked: nx.deleteCertificate(String(certRow.modelData.id))
                    }
                  }
                }
              }
              TextField {
                id: certPathField
                width: parent.width
                text: root.pendingCertPath
                placeholderText: strings.t("certs.path")
                foreground: root.foreground
                font.family: root.fontFamily
                enabled: !root.changesLocked
                onTextChanged: root.pendingCertPath = text
                onActiveFocusChanged: root.syncManageFocus()
                Keys.onEscapePressed: root.closePage()
              }
              Button {
                text: strings.t("certs.choose")
                foreground: root.foreground
                fontFamily: root.fontFamily
                enabled: !nx.managing && !root.changesLocked
                opacity: root.changesLocked ? 0.45 : 1
                onClicked: nx.pickCertificate(strings.t("certs.pickerTitle"))
              }
              TextField {
                id: certPasswordField
                width: parent.width
                text: root.certPassword
                password: true
                placeholderText: strings.t("certs.password")
                foreground: root.foreground
                font.family: root.fontFamily
                enabled: !root.changesLocked
                onTextChanged: root.certPassword = text
                onActiveFocusChanged: root.syncManageFocus()
                Keys.onEscapePressed: root.closePage()
              }
              Button {
                text: strings.t("certs.import")
                selected: true
                foreground: root.foreground
                fontFamily: root.fontFamily
                enabled: root.pendingCertPath !== "" && !nx.managing && !root.changesLocked
                opacity: root.changesLocked ? 0.45 : 1
                onClicked: nx.addCertificate(root.pendingCertPath, root.certPassword)
              }
            }

            Column {
              visible: root.page === "logs"
              width: parent.width
              spacing: Style.space(8)
              PanelSectionHeader {
                text: strings.t("action.logs")
                foreground: root.foreground
                fontFamily: root.fontFamily
              }
              Row {
                spacing: Style.space(8)
                Button {
                  text: strings.t("logs.export")
                  foreground: root.foreground
                  fontFamily: root.fontFamily
                  enabled: !nx.managing
                  onClicked: nx.exportLogs()
                }
                Button {
                  text: (nx.manageSettings.debugOn === true) ? strings.t("logs.debugOff") : strings.t("logs.debugOn")
                  foreground: root.foreground
                  fontFamily: root.fontFamily
                  enabled: !nx.managing
                  onClicked: nx.setDebugLog(nx.manageSettings.debugOn !== true)
                }
              }
              Text {
                visible: nx.exportedPath !== ""
                width: parent.width
                textFormat: Text.PlainText
                text: strings.t("logs.exported").arg(nx.exportedPath)
                color: root.dim
                font.family: root.fontFamily
                font.pixelSize: root.styleFont.caption
                wrapMode: Text.WrapAnywhere
              }
              Text {
                visible: nx.logLines.length === 0
                width: parent.width
                textFormat: Text.PlainText
                text: strings.t("logs.empty")
                color: root.dim
                font.family: root.fontFamily
                font.pixelSize: root.styleFont.body
              }
              Column {
                visible: nx.logLines.length > 0
                width: parent.width
                spacing: Style.space(4)
                Repeater {
                  model: nx.logLines
                  Text {
                    required property string modelData
                    width: parent.width
                    textFormat: Text.PlainText
                    text: Model.plainText(modelData, 180)
                    color: root.dim
                    font.family: root.fontFamily
                    font.pixelSize: root.styleFont.caption
                    wrapMode: Text.Wrap
                  }
                }
              }
            }

            Column {
              visible: root.page === "settings"
              width: parent.width
              spacing: Style.space(8)
              PanelSectionHeader {
                text: strings.t("action.advanced")
                foreground: root.foreground
                fontFamily: root.fontFamily
              }
              FieldCaption { text: strings.t("settings.mtu") }
              TextField {
                id: settingsMtuField
                width: parent.width
                text: String(root.settingsMtu)
                placeholderText: strings.t("settings.mtuHint")
                foreground: root.foreground
                font.family: root.fontFamily
                enabled: !root.changesLocked
                opacity: root.changesLocked ? 0.45 : 1
                onTextChanged: root.settingsMtu = parseInt(text, 10) || 0
                onActiveFocusChanged: root.syncManageFocus()
                Keys.onEscapePressed: root.closePage()
              }
              Toggle {
                width: parent.width
                label: strings.t("settings.tls")
                checked: root.settingsTls
                foreground: root.foreground
                fontFamily: root.fontFamily
                enabled: !root.changesLocked
                opacity: root.changesLocked ? 0.45 : 1
                onClicked: if (!root.changesLocked) root.settingsTls = !root.settingsTls
              }
              Toggle {
                width: parent.width
                label: strings.t("settings.upgrade")
                checked: root.settingsUpgrade
                foreground: root.foreground
                fontFamily: root.fontFamily
                enabled: !root.changesLocked
                opacity: root.changesLocked ? 0.45 : 1
                onClicked: if (!root.changesLocked) root.settingsUpgrade = !root.settingsUpgrade
              }
              FieldCaption { text: strings.t("settings.browser") }
              Flow {
                width: parent.width
                spacing: Style.space(6)
                opacity: root.changesLocked ? 0.45 : 1
                Repeater {
                  model: root.browserChoices
                  Button {
                    required property var modelData
                    text: String(modelData.label)
                    bordered: true
                    selected: root.settingsBrowser === String(modelData.value)
                    foreground: root.foreground
                    fontFamily: root.fontFamily
                    enabled: !root.changesLocked
                    onClicked: root.settingsBrowser = String(modelData.value)
                  }
                }
              }
              Button {
                text: nx.managing ? strings.t("form.saving") : strings.t("form.save")
                selected: true
                foreground: root.foreground
                fontFamily: root.fontFamily
                enabled: !nx.managing && !root.changesLocked
                opacity: root.changesLocked ? 0.45 : 1
                onClicked: nx.saveSettings({
                  mtu: root.settingsMtu,
                  forceTls12Only: root.settingsTls,
                  disableAutoUpgrade: root.settingsUpgrade,
                  browser: root.settingsBrowser
                })
              }
            }

            Column {
              visible: root.page === "proxy"
              width: parent.width
              spacing: Style.space(8)
              PanelSectionHeader {
                text: strings.t("action.proxy")
                foreground: root.foreground
                fontFamily: root.fontFamily
              }
              Toggle {
                width: parent.width
                label: strings.t("proxy.enabled")
                checked: root.proxyEnabled
                foreground: root.foreground
                fontFamily: root.fontFamily
                enabled: !root.changesLocked
                opacity: root.changesLocked ? 0.45 : 1
                onClicked: if (!root.changesLocked) root.proxyEnabled = !root.proxyEnabled
              }
              FieldCaption { text: strings.t("proxy.server") }
              TextField {
                id: proxyServerField
                width: parent.width
                text: root.proxyServer
                placeholderText: strings.t("proxy.serverHint")
                foreground: root.foreground
                font.family: root.fontFamily
                enabled: !root.changesLocked
                opacity: root.changesLocked ? 0.45 : 1
                onTextChanged: root.proxyServer = text
                onActiveFocusChanged: root.syncManageFocus()
                Keys.onEscapePressed: root.closePage()
              }
              FieldCaption { text: strings.t("proxy.user") }
              TextField {
                id: proxyUserField
                width: parent.width
                text: root.proxyUser
                placeholderText: strings.t("proxy.user")
                foreground: root.foreground
                font.family: root.fontFamily
                enabled: !root.changesLocked
                opacity: root.changesLocked ? 0.45 : 1
                onTextChanged: root.proxyUser = text
                onActiveFocusChanged: root.syncManageFocus()
                Keys.onEscapePressed: root.closePage()
              }
              FieldCaption { text: strings.t("proxy.password") }
              TextField {
                id: proxyPasswordField
                width: parent.width
                text: root.proxyPassword
                password: true
                placeholderText: strings.t("proxy.password")
                foreground: root.foreground
                font.family: root.fontFamily
                enabled: !root.changesLocked
                opacity: root.changesLocked ? 0.45 : 1
                onTextChanged: root.proxyPassword = text
                onActiveFocusChanged: root.syncManageFocus()
                Keys.onEscapePressed: root.closePage()
              }
              FieldCaption { text: strings.t("proxy.bypass") }
              TextField {
                id: proxyBypassField
                width: parent.width
                text: root.proxyBypass
                placeholderText: strings.t("proxy.bypass")
                foreground: root.foreground
                font.family: root.fontFamily
                enabled: !root.changesLocked
                opacity: root.changesLocked ? 0.45 : 1
                onTextChanged: root.proxyBypass = text
                onActiveFocusChanged: root.syncManageFocus()
                Keys.onEscapePressed: root.closePage()
              }
              Button {
                text: nx.managing ? strings.t("form.saving") : strings.t("form.save")
                selected: true
                foreground: root.foreground
                fontFamily: root.fontFamily
                enabled: !nx.managing && !root.changesLocked
                opacity: root.changesLocked ? 0.45 : 1
                onClicked: nx.saveProxy({
                  enabled: root.proxyEnabled,
                  server: root.proxyServer,
                  username: root.proxyUser,
                  password: root.proxyPassword,
                  bypass: root.proxyBypass
                })
              }
            }
          }

          BorderSurface {
            id: pendingLoginNotice
            visible: root.showCancelPending
            width: parent.width
            radius: Style.cornerRadius
            color: Style.normalFillFor(root.urgent)
            borderSpec: Border.flat(root.urgent, Style.normalBorderWidth)
            implicitHeight: pendingLoginColumn.implicitHeight + Style.space(16)

            Column {
              id: pendingLoginColumn
              anchors.left: parent.left
              anchors.right: parent.right
              anchors.verticalCenter: parent.verticalCenter
              anchors.leftMargin: Style.space(10)
              anchors.rightMargin: Style.space(10)
              spacing: Style.space(8)

              Text {
                width: parent.width
                textFormat: Text.PlainText
                text: root.cancelPendingArmed ? strings.t("login.pendingConfirm") : strings.t("login.pendingNotice")
                color: root.urgent
                font.family: root.fontFamily
                font.pixelSize: root.styleFont.bodySmall
                wrapMode: Text.WordWrap
              }

              Row {
                spacing: Style.space(8)

                Button {
                  visible: !root.cancelPendingArmed
                  text: strings.t("login.cancelPending")
                  bordered: true
                  foreground: root.foreground
                  fontFamily: root.fontFamily
                  enabled: !root.busy
                  opacity: enabled ? 1 : 0.45
                  onClicked: root.cancelPendingArmed = true
                }

                Button {
                  visible: root.cancelPendingArmed
                  text: strings.t("login.cancelPendingConfirm")
                  selected: true
                  foreground: root.urgent
                  fontFamily: root.fontFamily
                  enabled: !root.busy
                  opacity: enabled ? 1 : 0.45
                  onClicked: {
                    root.cancelPendingArmed = false
                    nx.cancelPendingLogin()
                  }
                }

                Button {
                  visible: root.cancelPendingArmed
                  text: strings.t("form.cancel")
                  bordered: true
                  foreground: root.foreground
                  fontFamily: root.fontFamily
                  enabled: !root.busy
                  onClicked: root.cancelPendingArmed = false
                }
              }
            }
          }

          ErrorNotice {
            id: formError
            visible: root.errorText !== "" && !(root.showCancelPending && (root.lastError === "Another NetExtender login is already in progress" || root.lastError === "NetExtender is still waiting for the verification code"))
            width: parent.width
            message: root.errorText
          }
        }
      }
    }
  }

  component ProfileRow: CursorSurface {
    id: profileRow
    property var profile: null
    property int rowIndex: 0
    readonly property string profileName: Model.profileLabel(profile)
    readonly property string profileMeta: Model.profileDetail(profile)
    readonly property bool currentProfile: root.active && root.connection !== "" && profile && String(profile.name) === root.connection

    hasCursor: root.cursorActive && root.focusSection === "profiles" && root.profileIndex === rowIndex
    current: currentProfile
    foreground: root.foreground
    implicitHeight: Math.max(profileContent.implicitHeight, profileActions.implicitHeight) + root.styleSpacing.rowPaddingX

    MouseArea {
      anchors.left: parent.left
      anchors.top: parent.top
      anchors.bottom: parent.bottom
      anchors.right: profileActions.left
      hoverEnabled: true
      cursorShape: Qt.PointingHandCursor
      onEntered: {
        root.cursorActive = true
        root.focusSection = "profiles"
        if (root.profileIndex !== profileRow.rowIndex) root.deleteArmed = false
        root.profileIndex = profileRow.rowIndex
      }
      onClicked: {
        root.deleteArmed = false
        root.profileIndex = profileRow.rowIndex
        root.connectSelected()
      }
    }

    Column {
      id: profileContent
      anchors.left: parent.left
      anchors.right: profileActions.left
      anchors.verticalCenter: parent.verticalCenter
      anchors.leftMargin: Style.space(10)
      anchors.rightMargin: Style.space(8)
      spacing: Style.space(1)

      Text {
        width: parent.width
        textFormat: Text.PlainText
        text: profileRow.profileName
        color: root.foreground
        font.family: root.fontFamily
        font.pixelSize: root.styleFont.body
        font.bold: profileRow.currentProfile
        elide: Text.ElideRight
      }

      Text {
        visible: text !== ""
        width: parent.width
        textFormat: Text.PlainText
        text: profileRow.currentProfile ? strings.t("profiles.current").arg(profileRow.profileMeta) : profileRow.profileMeta
        color: root.dim
        font.family: root.fontFamily
        font.pixelSize: root.styleFont.caption
        elide: Text.ElideRight
      }
    }

    Row {
      id: profileActions
      anchors.right: parent.right
      anchors.rightMargin: Style.space(6)
      anchors.verticalCenter: parent.verticalCenter
      spacing: Style.space(2)

      PanelActionButton {
        visible: profileRow.profile && profileRow.profile.passwordSaved === true
        iconText: "󰌾"
        tooltipText: strings.t("action.forgetPassword")
        foreground: root.foreground
        fontFamily: root.fontFamily
        hasCursor: root.cursorActive && root.focusSection === "actions" && root.profileIndex === profileRow.rowIndex && root.actionFocus === "forget"
        onHovered: function(on) {
          if (!on) return
          root.cursorActive = true
          root.focusSection = "actions"
          root.actionFocus = "forget"
          if (root.profileIndex !== profileRow.rowIndex) root.deleteArmed = false
          root.profileIndex = profileRow.rowIndex
        }
        onClicked: {
          root.deleteArmed = false
          root.profileIndex = profileRow.rowIndex
          root.forgetSelectedPassword()
        }
      }

      PanelActionButton {
        iconText: "󰏫"
        tooltipText: strings.t("action.edit")
        foreground: root.foreground
        fontFamily: root.fontFamily
        enabled: !root.changesLocked
        hasCursor: root.cursorActive && root.focusSection === "actions" && root.profileIndex === profileRow.rowIndex && root.actionFocus === "edit"
        onHovered: function(on) {
          if (!on) return
          root.cursorActive = true
          root.focusSection = "actions"
          root.actionFocus = "edit"
          if (root.profileIndex !== profileRow.rowIndex) root.deleteArmed = false
          root.profileIndex = profileRow.rowIndex
        }
        onClicked: {
          root.deleteArmed = false
          root.profileIndex = profileRow.rowIndex
          root.openEdit()
        }
      }

      PanelActionButton {
        readonly property bool confirming: root.deleteArmed && root.profileIndex === profileRow.rowIndex
        iconText: confirming ? "󰄬" : "󰆴"
        tooltipText: confirming ? strings.t("action.deleteConfirm") : strings.t("action.delete")
        foreground: root.foreground
        hoverColor: confirming ? root.urgent : root.foreground
        fontFamily: root.fontFamily
        enabled: !root.changesLocked
        hasCursor: root.cursorActive && root.focusSection === "actions" && root.profileIndex === profileRow.rowIndex && root.actionFocus === "delete"
        onHovered: function(on) {
          if (!on) return
          root.cursorActive = true
          root.focusSection = "actions"
          root.actionFocus = "delete"
          if (root.profileIndex !== profileRow.rowIndex) root.deleteArmed = false
          root.profileIndex = profileRow.rowIndex
        }
        onClicked: {
          if (root.profileIndex !== profileRow.rowIndex) root.deleteArmed = false
          root.profileIndex = profileRow.rowIndex
          root.requestDelete()
        }
      }
    }
  }

  component ManageButton: Button {
    id: manageButton
    property string label: ""
    property string iconGlyph: ""
    property string target: ""
    property int rowIndex: 0
    bordered: true
    leftAlign: true
    text: manageButton.label
    iconText: manageButton.iconGlyph
    foreground: root.foreground
    fontFamily: root.fontFamily
    hasCursor: root.cursorActive && root.focusSection === "manage" && root.manageIndex === manageButton.rowIndex
    onHovered: function(on) {
      if (!on) return
      root.cursorActive = true
      root.focusSection = "manage"
      root.manageIndex = manageButton.rowIndex
    }
    onClicked: root.openPage(manageButton.target)
  }

  component ChoiceRow: BorderSurface {
    id: choiceRow
    property string keyText: ""
    property string label: ""
    property bool hasCursor: false
    property bool isDecline: false
    readonly property bool hot: choiceMouse.containsMouse || choiceRow.hasCursor
    readonly property color tintColor: choiceRow.isDecline && choiceRow.hot ? root.urgent : root.foreground
    signal clicked()
    signal hovered(bool isHovered)
    width: parent ? parent.width : 0
    radius: Style.cornerRadius
    color: choiceRow.hot ? Style.hoverFillFor(choiceRow.tintColor) : Style.normalFillFor(root.foreground)
    borderSpec: choiceRow.hot
      ? (choiceRow.isDecline ? Border.flat(root.urgent, Style.normalBorderWidth) : Border.controlSpec("hover-cursor", root.foreground, Commons.Color.accent))
      : Border.controlSpec("normal", root.foreground, Commons.Color.accent)
    implicitHeight: Math.max(choiceKeyBadge.implicitHeight, choiceLabelText.implicitHeight) + Style.space(14)

    BorderSurface {
      id: choiceKeyBadge
      anchors.left: parent.left
      anchors.leftMargin: Style.space(8)
      anchors.verticalCenter: parent.verticalCenter
      radius: Style.cornerRadius
      color: choiceRow.hot ? Style.hoverFillFor(choiceRow.tintColor) : "transparent"
      borderSpec: Border.flat(choiceRow.hot ? choiceRow.tintColor : root.dim, Style.normalBorderWidth)
      implicitWidth: Math.max(Style.space(26), choiceKeyText.implicitWidth + Style.space(10))
      implicitHeight: Math.max(Style.space(22), choiceKeyText.implicitHeight + Style.space(6))

      Text {
        id: choiceKeyText
        anchors.centerIn: parent
        textFormat: Text.PlainText
        text: choiceRow.keyText
        color: choiceRow.tintColor
        font.family: root.fontFamily
        font.pixelSize: root.styleFont.caption
        font.weight: Font.Medium
      }
    }

    Text {
      id: choiceLabelText
      anchors.left: choiceKeyBadge.right
      anchors.leftMargin: Style.space(10)
      anchors.right: parent.right
      anchors.rightMargin: Style.space(10)
      anchors.verticalCenter: parent.verticalCenter
      textFormat: Text.PlainText
      text: choiceRow.label
      color: choiceRow.tintColor
      font.family: root.fontFamily
      font.pixelSize: root.styleFont.bodySmall
      wrapMode: Text.WordWrap
    }

    MouseArea {
      id: choiceMouse
      anchors.fill: parent
      hoverEnabled: true
      cursorShape: Qt.PointingHandCursor
      onContainsMouseChanged: choiceRow.hovered(containsMouse)
      onClicked: choiceRow.clicked()
    }
  }

  component PromptDetailCard: BorderSurface {
    id: promptCard
    property string detail: ""
    property string copyKeyPrefix: "fp"
    property bool warnMissingFingerprint: false
    readonly property var parsed: Model.parseCertDetail(promptCard.detail)
    width: parent ? parent.width : 0
    radius: Style.cornerRadius
    color: Style.normalFillFor(root.foreground)
    borderSpec: Border.flat(promptCard.parsed.warning !== "" ? root.urgent : root.foreground, Style.normalBorderWidth)
    implicitHeight: promptCardContent.implicitHeight + Style.space(16)

    Column {
      id: promptCardContent
      anchors.left: parent.left
      anchors.right: parent.right
      anchors.verticalCenter: parent.verticalCenter
      anchors.leftMargin: Style.space(10)
      anchors.rightMargin: Style.space(10)
      spacing: Style.space(6)

      Row {
        visible: promptCard.parsed.warning !== ""
        width: parent.width
        spacing: Style.space(6)

        Text {
          textFormat: Text.PlainText
          text: "󰀦"
          color: root.urgent
          font.family: root.fontFamily
          font.pixelSize: root.styleFont.bodySmall
        }

        Text {
          width: parent.width - Style.space(22)
          textFormat: Text.PlainText
          text: promptCard.parsed.warning
          color: root.urgent
          font.family: root.fontFamily
          font.pixelSize: root.styleFont.caption
          font.weight: Font.Medium
          wrapMode: Text.WordWrap
        }
      }

      Column {
        visible: promptCard.parsed.fields.length > 0
        width: parent.width
        spacing: Style.space(3)

        Repeater {
          model: promptCard.parsed.fields
          Item {
            required property var modelData
            width: promptCardContent.width
            implicitHeight: Math.max(certFieldKey.implicitHeight, certFieldVal.implicitHeight)

            Text {
              id: certFieldKey
              anchors.left: parent.left
              anchors.top: parent.top
              width: Style.space(76)
              textFormat: Text.PlainText
              text: root.certFieldLabel(modelData.key)
              color: root.dim
              font.family: root.fontFamily
              font.pixelSize: root.styleFont.caption
              elide: Text.ElideRight
            }

            Text {
              id: certFieldVal
              anchors.left: certFieldKey.right
              anchors.leftMargin: Style.space(6)
              anchors.right: parent.right
              anchors.top: parent.top
              textFormat: Text.PlainText
              text: Model.plainText(modelData.value, 160)
              color: root.foreground
              font.family: root.fontFamily
              font.pixelSize: root.styleFont.caption
              wrapMode: Text.WrapAtWordBoundaryOrAnywhere
            }
          }
        }
      }

      Column {
        visible: promptCard.parsed.fingerprints.length > 0
        width: parent.width
        spacing: Style.space(6)

        Repeater {
          model: promptCard.parsed.fingerprints
          BorderSurface {
            id: fpItem
            required property var modelData
            readonly property string fpCopyKey: promptCard.copyKeyPrefix + ":" + String(fpItem.modelData.label || "")
            readonly property bool copied: root.copiedKey === fpItem.fpCopyKey && fpItem.fpCopyKey !== ""
            width: promptCardContent.width
            radius: Style.cornerRadius
            color: Style.normalFillFor(root.foreground)
            borderSpec: Border.flat(root.foreground, Style.normalBorderWidth)
            implicitHeight: fpColumn.implicitHeight + Style.space(12)

            Column {
              id: fpColumn
              anchors.left: parent.left
              anchors.right: parent.right
              anchors.verticalCenter: parent.verticalCenter
              anchors.leftMargin: Style.space(8)
              anchors.rightMargin: Style.space(6)
              spacing: Style.space(4)

              Item {
                width: parent.width
                implicitHeight: Math.max(fpHeaderText.implicitHeight, fpCopyBtn.implicitHeight)

                Text {
                  id: fpHeaderText
                  anchors.left: parent.left
                  anchors.verticalCenter: parent.verticalCenter
                  textFormat: Text.PlainText
                  text: String(fpItem.modelData.label || "")
                  color: root.dim
                  font.family: root.fontFamily
                  font.pixelSize: root.styleFont.caption
                  font.weight: Font.Medium
                }

                PanelActionButton {
                  id: fpCopyBtn
                  anchors.right: parent.right
                  anchors.verticalCenter: parent.verticalCenter
                  iconText: fpItem.copied ? "󰄬" : "󰆏"
                  tooltipText: fpItem.copied ? strings.t("action.copied") : strings.t("cert.copyFingerprint")
                  foreground: root.foreground
                  fontFamily: root.fontFamily
                  onClicked: {
                    if (nx.copyText(String(fpItem.modelData.raw || ""))) root._pendingCopyKey = fpItem.fpCopyKey
                  }
                }
              }

              Text {
                width: parent.width
                textFormat: Text.PlainText
                text: String(fpItem.modelData.formatted || "")
                color: root.foreground
                font.family: root.fontFamily
                font.pixelSize: root.styleFont.caption
                lineHeight: 1.25
                wrapMode: Text.WrapAtWordBoundaryOrAnywhere
              }
            }
          }
        }
      }

      Text {
        visible: promptCard.warnMissingFingerprint && promptCard.parsed.fingerprints.length === 0
        width: parent.width
        textFormat: Text.PlainText
        text: strings.t("cert.noFingerprint")
        color: root.urgent
        font.family: root.fontFamily
        font.pixelSize: root.styleFont.caption
        wrapMode: Text.WordWrap
      }

      Column {
        visible: promptCard.parsed.other.length > 0
        width: parent.width
        spacing: Style.space(2)

        Repeater {
          model: promptCard.parsed.other
          Text {
            required property string modelData
            width: promptCardContent.width
            textFormat: Text.PlainText
            text: Model.plainText(modelData, 180)
            color: root.foreground
            font.family: root.fontFamily
            font.pixelSize: root.styleFont.caption
            wrapMode: Text.WrapAtWordBoundaryOrAnywhere
          }
        }
      }
    }
  }

  component ErrorNotice: BorderSurface {
    id: errorNotice
    property string message: ""
    width: parent ? parent.width : 0
    radius: Style.cornerRadius
    color: Style.normalFillFor(root.urgent)
    borderSpec: Border.flat(root.urgent, Style.normalBorderWidth)
    implicitHeight: noticeText.implicitHeight + Style.space(16)

    Text {
      id: noticeText
      anchors.left: parent.left
      anchors.right: parent.right
      anchors.verticalCenter: parent.verticalCenter
      anchors.leftMargin: Style.space(10)
      anchors.rightMargin: Style.space(10)
      textFormat: Text.PlainText
      text: errorNotice.message
      color: root.urgent
      font.family: root.fontFamily
      font.pixelSize: root.styleFont.bodySmall
      wrapMode: Text.WordWrap
    }
  }

  component CommandCopyBox: BorderSurface {
    id: cmdBox
    property string command: ""
    property string copyKey: ""
    readonly property bool copied: root.copiedKey === cmdBox.copyKey && cmdBox.copyKey !== ""
    width: parent ? parent.width : 0
    radius: Style.cornerRadius
    color: Style.normalFillFor(root.foreground)
    borderSpec: Border.flat(root.foreground, Style.normalBorderWidth)
    implicitHeight: Math.max(cmdText.implicitHeight, copyBtn.implicitHeight) + Style.space(12)

    Text {
      id: cmdText
      anchors.left: parent.left
      anchors.right: copyBtn.left
      anchors.verticalCenter: parent.verticalCenter
      anchors.leftMargin: Style.space(10)
      anchors.rightMargin: Style.space(6)
      textFormat: Text.PlainText
      text: cmdBox.command
      color: root.foreground
      font.family: root.fontFamily
      font.pixelSize: root.styleFont.caption
      elide: Text.ElideRight
    }

    PanelActionButton {
      id: copyBtn
      anchors.right: parent.right
      anchors.rightMargin: Style.space(6)
      anchors.verticalCenter: parent.verticalCenter
      iconText: cmdBox.copied ? "󰄬" : "󰆏"
      tooltipText: cmdBox.copied ? strings.t("action.copied") : strings.t("action.copy")
      foreground: root.foreground
      fontFamily: root.fontFamily
      onClicked: {
        if (nx.copyText(cmdBox.command)) root._pendingCopyKey = cmdBox.copyKey
      }
    }
  }

  component FieldCaption: Text {
    width: parent ? parent.width : 0
    textFormat: Text.PlainText
    color: root.dim
    font.family: root.fontFamily
    font.pixelSize: root.styleFont.caption
  }

  component InfoPair: Item {
    id: infoPair
    property string label: ""
    property string value: ""
    visible: value !== ""
    width: parent.width
    implicitHeight: Math.max(infoLabel.implicitHeight, infoValue.implicitHeight)

    Text {
      id: infoLabel
      anchors.left: parent.left
      anchors.top: parent.top
      textFormat: Text.PlainText
      text: infoPair.label
      color: root.foreground
      opacity: 0.6
      font.family: root.fontFamily
      font.pixelSize: root.styleFont.bodySmall
    }
    Text {
      id: infoValue
      anchors.left: infoLabel.right
      anchors.leftMargin: Style.space(8)
      anchors.right: parent.right
      anchors.top: parent.top
      textFormat: Text.PlainText
      text: Model.plainText(infoPair.value, 200)
      color: root.foreground
      font.family: root.fontFamily
      font.pixelSize: root.styleFont.bodySmall
      wrapMode: Text.Wrap
      horizontalAlignment: Text.AlignRight
    }
  }
}
