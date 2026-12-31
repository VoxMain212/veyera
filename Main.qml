import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtQuick.Dialogs
import QtQuick.Window

ApplicationWindow {
    id: win
    visible: true
    width: 1060
    height: 720
    minimumWidth: 940
    minimumHeight: 660
    title: "Veyera"
    color: (win.light ? "#f4f5f8" : "#101014")
    property var s: api.state
    property bool light: !!s.light
    property bool english: s.language==="en"
    function trText(value) {
        return english && s.catalog ? (s.catalog[value] || value) : value;
    }
    Popup {
        id: welcome
        anchors.centerIn: Overlay.overlay
        modal: true
        visible: !!s.welcome
        width: 580
        height: 370
        padding: 28
        closePolicy: Popup.NoAutoClose
        background: Rectangle { color:card; radius:20; border.color:accent }
        ColumnLayout {
            anchors.fill:parent
            spacing:12
            Title { text:win.trText("Добро пожаловать в Veyera") }
            Txt {
                Layout.fillWidth:true
                wrapMode:Text.WordWrap
                text:win.trText("Выберите язык и оформление. Настройки защиты сохранятся. Проверка обновлений через GitHub включается отдельно.")
            }
            Row {
                spacing:10
                Btn { label:"Русский"; primary:!win.english; onTapped:run("language","ru") }
                Btn { label:"English"; primary:win.english; onTapped:run("language","en") }
            }
            Row {
                spacing:10
                Btn { label:win.trText("Тёмная"); primary:!win.light; onTapped:run("light","off") }
                Btn { label:win.trText("Светлая"); primary:win.light; onTapped:run("light","on") }
            }
            Txt { Layout.fillWidth:true; wrapMode:Text.WordWrap; color:muted; text:s.valid ? win.trText("Базы ClamAV готовы") : win.trText("Проверьте установку ClamAV и обновление баз") }
            RowLayout {
                Btn { label:win.trText("Настроить защиту"); onTapped:{ page=4; run("welcome"); } }
                Btn { label:win.trText("Начать"); primary:true; onTapped:run("welcome") }
            }
        }
    }
    property int page: 0
    property var selectedDays: s.days || [0,1,2,3,4,5,6]
    property string timerSpec: String(hr.value)+"|"+String(minutes.value)+"|"+selectedDays.join(",")
    property int choice: 0
    property string targetPath: ""
    property bool trayActive: false
    onClosing: close => {
        if (trayActive) {
            close.accepted = false;
            Qt.callLater(() => win.hide());
        }
    }
    property var usbFirst: (s.pending || [])[0]
    function duration(t) {
        return Math.floor(t / 60) + ":" + String(Math.floor(t % 60)).padStart(2, "0");
    }
    function progressText() {
        let c = s.current;
        let now = duration(c.elapsed || c.seconds || 0);
        if (c.phase === "Подготовка")
            return win.trText("Подготовка  ·  Найдено: ") + (c.total + c.cached) + "  ·  " + now;
        if (!c.total)
            return now + win.trText("  ·  Файлов: ") + (c.count || 0) + win.trText("  ·  Находок: ") + (c.hits || []).length;
        return c.percent + "%   ·   " + c.done + " / " + c.total + "   ·   " + now + (c.eta >= 0 ? win.trText("   ·   Осталось ≈ ") + duration(c.eta) : "");
    }
    FileDialog {
        id: excludeFile
        title: win.trText("Исключить файл")
        onAccepted: confirm("add", selectedFile.toString(), win.trText("Исключить файл из проверок Veyera? Системная защита останется без изменений."))
    }
    FolderDialog {
        id: excludeFolder
        title: win.trText("Исключить папку")
        onAccepted: confirm("add", selectedFolder.toString(), win.trText("Исключить папку из проверок Veyera? Системная защита останется без изменений."))
    }
    FolderDialog {
        id: watchFolder
        title: win.trText("Добавить папку в мониторинг")
        onAccepted: run("folder_add", selectedFolder.toString())
    }
    FileDialog {
        id: reputationFile
        title: win.trText("Выберите файл для поиска по SHA-256")
        onAccepted: confirm("vt", selectedFile.toString(), win.trText("Открыть VirusTotal в браузере? Сервис получит SHA-256, по которому можно определить известный ему файл. Содержимое и путь Veyera не отправляет.\n")+selectedFile.toString())
    }
    FileDialog {
        id: ruleFile
        title: win.trText("Загрузить локальное правило YARA")
        nameFilters: ["YARA (*.yar *.yara)"]
        onAccepted: confirm("rule",selectedFile.toString(),win.trText("Доверяете источнику? Правило заменит предыдущее и будет применяться в следующих проверках ClamAV."))
    }
    function selectPath(url) {
        targetPath = url.toString();
        choice = 2;
        page = 1;
    }
    onPageChanged: if (scroll)
        scroll.contentItem.contentY = 0
    property var titles: [win.trText("Обзор"), win.trText("Проверка"), win.trText("История"), win.trText("Карантин"), win.trText("Настройки"), win.trText("События"), win.trText("Аудит")]
    property color accent: (win.light ? "#bf183b" : "#ff586c")
    property color muted: (win.light ? "#575663" : "#aaa7b3")
    property color card: (win.light ? "#ffffff" : "#1c1c22")
    property var profiles: [win.trText("Экономный"), win.trText("Баланс"), win.trText("Быстрый")]
    function details(index) {
        let r = s.reports[index];
        if (!r)
            return;
        if (!r.paths) {
            run("report", String(index));
            return;
        }
        summary.entry = r;
        summary.open();
    }
    Popup {
        id: summary
        property var entry: ({})
        anchors.centerIn: Overlay.overlay
        width: 640
        height: 480
        modal: true
        focus: true
        padding: 24
        background: Rectangle {
            color: card
            radius: 18
            border.color: (win.light ? "#dcdce4" : "#3b3940")
        }
        ColumnLayout {
            anchors.fill: parent
            spacing: 16
            RowLayout {
                Title {
                    text: summary.entry.title || ""
                    Layout.fillWidth: true
                }
                Btn {
                    label: win.trText("Закрыть")
                    onTapped: summary.close()
                }
            }
            Txt {
                text: (summary.entry.status || "") + "   ·   " + (summary.entry.date || "")
                color: summary.entry.hits?.length || summary.entry.errors ? (win.light ? "#924100" : "#ffbb86") : (win.light ? "#25232e" : "#f4f4f6")
            }
            Txt {
                text: win.trText("Файлов: ") + summary.entry.count + win.trText("     Время: ") + summary.entry.seconds + win.trText(" с     Предупреждений: ") + summary.entry.errors
            }
            ScrollView {
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                TextArea {
                    readOnly: true
                    selectByMouse: true
                    wrapMode: TextEdit.WrapAnywhere
                    color: (win.light ? "#31323e" : "#d5dfe9")
                    font.pixelSize: 14
                    textFormat: TextEdit.PlainText
                    background: Rectangle {
                        radius: 10
                        color: (win.light ? "#f4f5f8" : "#131317")
                    }
                    padding: 14
                    text: ((summary.entry.analysis||[]).length ? win.trText("Признаки риска · требуют проверки\n")+summary.entry.analysis.join("\n")+"\n\n" : "") + (summary.entry.original ? win.trText("Исходный путь: ") + summary.entry.original + "\n" : "") + (summary.entry.empty ? win.trText("Пустых файлов: ")+summary.entry.empty+"\n" : "") + win.trText("Проверено ранее: ") + (summary.entry.resumed || 0) + win.trText("   ·   Из кэша: ") + (summary.entry.cached || 0) + win.trText("   ·   Исключено: ") + (summary.entry.omitted || 0) + "\n" + (summary.entry.exceptions || []).join("\n") + win.trText("\n\nОбласть проверки\n") + (summary.entry.paths || []).join("\n") + win.trText("\n\nОбнаружения\n") + ((summary.entry.hits || []).map(h => h.signature + "  ·  " + h.path).join("\n") || win.trText("Нет записей")) + win.trText("\n\nНедоступно при обходе: ") + (summary.entry.skipped || 0) + "\n" + (summary.entry.unavailable || []).join("\n") + win.trText("\n\nЗакрытые каталоги служб вне области проверки: ") + (summary.entry.excluded || []).length + "\n" + (summary.entry.excluded || []).join("\n") + win.trText("\n\nПредупреждения (до 30)\n") + ((summary.entry.warnings || []).join("\n") || win.trText("Нет записей"))
                }
            }
            Btn {
                visible: !!summary.entry.appimage
                enabled: !s.busy && !s.game
                label: win.trText("Запустить AppImage")
                primary: true
                onTapped: {
                    summary.close();
                    confirm("launch",summary.entry.key,win.trText("Запустить программу с правами вашего пользователя? Проверка не гарантирует безопасность. Продолжайте только для доверенного источника.\n")+summary.entry.paths[0]);
                }
            }
            Btn {
                visible: summary.entry.mode !== "vault" && (summary.entry.retry || []).length > 0
                enabled: !s.busy && !s.game
                label: win.trText("Повторить с повышенными лимитами")
                onTapped: {
                    run("retry", summary.entry.key);
                    summary.close();
                    page = 1;
                }
            }
            Btn {
                visible: summary.entry.mode !== "vault" && (summary.entry.hits || []).length > 0
                label: win.trText("Перейти к находкам")
                primary: true
                onTapped: {
                    summary.close();
                    page = 3;
                }
            }
        }
    }
    property string pending: ""
    property string value: ""
    function run(op, val = "") {
        api.action(op, val);
    }
    function confirm(op, val, txt) {
        pending = op;
        value = val;
        question.text = txt;
        question.open();
    }
    component Txt: Text {
        color: (win.light ? "#191920" : "#f7f5f8")
        font.family: "Noto Sans"
        font.pixelSize: 14
        textFormat: Text.PlainText
        elide: Text.ElideRight
        verticalAlignment: Text.AlignVCenter
    }
    component Btn: Rectangle {
        property string label: ""
        property bool primary: false
        signal tapped
        implicitWidth: caption.implicitWidth + 34
        implicitHeight: 40
        radius: 10
        color: primary ? (hover.hovered ? "#ff5169" : "#df2442") : (hover.hovered ? (win.light ? "#dedfe6" : "#433942") : (win.light ? "#eceef3" : "#302d35"))
        opacity: enabled ? 1 : .48
        Txt {
            id: caption
            anchors.centerIn: parent
            text: parent.label
            color: parent.primary ? "#ffffff" : (win.light ? "#26242d" : "#edf4ff")
            font.weight: 600
            font.pixelSize: 13
        }
        HoverHandler {
            id: hover
            cursorShape: Qt.PointingHandCursor
        }
        TapHandler {
            onTapped: parent.tapped()
        }
        activeFocusOnTab: true
        Behavior on color {
            ColorAnimation {
                duration: 120
            }
        }
        Keys.onReturnPressed: tapped()
        Keys.onSpacePressed: tapped()
        border.color: activeFocus ? "white" : "transparent"
        Accessible.role: Accessible.Button
        Accessible.name: label
        Accessible.onPressAction: tapped()
    }
    component Panel: Rectangle {
        color: card
        radius: 14
        border.color: (win.light ? "#dfdfe7" : "#302d34")
        Layout.fillWidth: true
    }
    component Title: Txt {
        font.pixelSize: 18
        font.weight: 600
    }
    component Line: Panel {
        property string heading: ""
        property string detail: ""
        property string button: ""
        signal tapped
        implicitHeight: 76
        Column {
            anchors.left: parent.left
            anchors.leftMargin: 20
            anchors.verticalCenter: parent.verticalCenter
            spacing: 5
            width: parent.width - rightBtn.width - 60
            Txt {
                text: parent.parent.heading
                font.weight: 600
                width: parent.width
            }
            Txt {
                text: parent.parent.detail
                color: muted
                font.pixelSize: 12
                width: parent.width
                elide: Text.ElideMiddle
            }
        }
        Btn {
            id: rightBtn
            visible: label !== ""
            label: parent.button
            anchors.right: parent.right
            anchors.rightMargin: 16
            anchors.verticalCenter: parent.verticalCenter
            onTapped: parent.tapped()
        }
    }
    FileDialog {
        id: file
        title: win.trText("Выберите файл")
        onAccepted: selectPath(selectedFile)
    }
    FolderDialog {
        id: folder
        title: win.trText("Выберите папку")
        onAccepted: selectPath(selectedFolder)
    }
    MessageDialog {
        id: eventDetail
        title: win.trText("Событие Veyera")
        buttons: MessageDialog.Ok
    }
    MessageDialog {
        id: question
        buttons: MessageDialog.Yes | MessageDialog.No
        onAccepted: run(pending, value)
    }
    Rectangle {
        id: side
        width: 205
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        color: (win.light ? "#ffffff" : "#16161a")
        Row {
            anchors.left: parent.left
            anchors.leftMargin: 25
            y: 29
            spacing: 10
            Image {
                source: "icons/logo.svg"
                width: 34
                height: 34
            }
            Txt {
                text: "Veyera"
                font.pixelSize: 24
                font.weight: 700
                font.letterSpacing: -.8
            }
        }
        Column {
            anchors.horizontalCenter: parent.horizontalCenter
            y: 109
            spacing: 7
            Repeater {
                model: titles
                delegate: Rectangle {
                    required property int index
                    required property string modelData
                    width: 175
                    height: 46
                    radius: 11
                    color: page === index ? (win.light ? "#ffe5eb" : "#3e1d27") : nav.hovered ? (win.light ? "#f6f0f3" : "#27262b") : "transparent"
                    Row {
                        anchors.verticalCenter: parent.verticalCenter
                        x: 16
                        spacing: 13
                        Image {
                            width: 20
                            height: 20
                            fillMode: Image.PreserveAspectFit
                            source: "icons/" + ["home", "scan", "clock", "box", "settings", "events", "pc"][index] + ".svg"
                        }
                        Txt {
                            text: modelData + (index===5 && s.unread ? "  ·  "+s.unread : "")
                            color: page === index ? accent : (win.light ? "#474452" : "#c3bfc9")
                            font.weight: page === index ? 600 : 500
                        }
                    }
                    HoverHandler {
                        id: nav
                        cursorShape: Qt.PointingHandCursor
                    }
                    TapHandler {
                        onTapped: page = index
                    }
                    activeFocusOnTab: true
                    Keys.onReturnPressed: page = index
                    border.color: activeFocus ? accent : "transparent"
                }
            }
        }
        Column {
            anchors.left: parent.left
            anchors.leftMargin: 26
            anchors.bottom: parent.bottom
            anchors.bottomMargin: 29
            spacing: 8
            Txt {
                text: s.version || "ClamAV"
                font.pixelSize: 13
                font.weight: 600
            }
            Txt {
                text: "Veyera  "+(s.build||"")+"   /   Linux"
                color: muted
                font.pixelSize: 12
            }
        }
    }
    ColumnLayout {
        anchors.left: side.right
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        anchors.margins: win.height < 700 ? 23 : 32
        spacing: win.height < 700 ? 13 : 21
        RowLayout {
            Layout.fillWidth: true
            Txt {
                text: titles[page]
                font.pixelSize: 28
                font.weight: 650
                font.letterSpacing: -.7
                Layout.fillWidth: true
            }
            Btn {
                visible: page===5 && !!s.unread
                label: win.trText("Прочитать все")
                onTapped: run("read")
            }
            Btn {
                label: s.batteryPaused ? win.trText("Пауза · батарея") : s.detected ? win.trText("Игра  ·  Пауза") : s.game ? win.trText("Игровой режим   •   Вкл") : win.trText("Игровой режим")
                primary: s.game
                onTapped: s.batteryPaused ? run("battery","off") : run("game", s.game ? "off" : "on")
            }
        }
        Panel {
            visible: page === 0 && !!usbFirst
            implicitHeight: 76
            RowLayout {
                anchors.fill: parent
                anchors.margins: 16
                spacing: 9
                Column {
                    Layout.fillWidth: true
                    spacing: 4
                    Title {
                        text: win.trText("Проверить USB-накопитель?")
                    }
                    Txt {
                        text: usbFirst?.path || ""
                        width: parent.width
                        color: muted
                        elide: Text.ElideMiddle
                    }
                }
                Btn {
                    label: win.trText("Пропустить")
                    onTapped: run("usb_ignore", usbFirst.id)
                }
                Btn {
                    label: win.trText("Проверить")
                    primary: true
                    enabled: !s.busy && !s.game
                    onTapped: run("usb_start", usbFirst.id)
                }
            }
        }
        Panel {
            visible: page === 0
            Layout.preferredHeight: Math.max(206, Math.min(260, win.height * .315))
            border.color: (win.light ? "#f2ccd6" : "#54242f")
            gradient: Gradient {
                orientation: Gradient.Horizontal
                GradientStop {
                    position: 0
                    color: (win.light ? "#fff8f9" : "#25191e")
                }
                GradientStop {
                    position: 1
                    color: (win.light ? "#ffd7df" : "#47101e")
                }
            }
            Image {
                source: "icons/radar.svg"
                anchors.verticalCenter: parent.verticalCenter
                anchors.right: parent.right
                height: parent.height - 2
                width: Math.min(height * 1.92, parent.width * .56)
                sourceSize.width: 920
                sourceSize.height: 480
            }
            Column {
                anchors.verticalCenter: parent.verticalCenter
                x: 28
                width: parent.width * .59
                spacing: 11
                Row {
                    spacing: 8
                    Rectangle {
                        width: 7
                        height: 7
                        radius: 4
                        color: accent
                        anchors.verticalCenter: parent.verticalCenter
                    }
                    Txt {
                        text: s.game ? win.trText("ИГРОВОЙ РЕЖИМ") : s.busy ? win.trText("СКАНИРОВАНИЕ") : s.hits.length ? win.trText("ТРЕБУЕТСЯ ВНИМАНИЕ") : win.trText("СОСТОЯНИЕ ЗАЩИТЫ")
                        font.pixelSize: 11
                        font.weight: 650
                        font.letterSpacing: 1.55
                        color: (win.light ? "#b62040" : "#ff98a4")
                    }
                }
                Txt {
                    width: parent.width
                    text: s.game ? win.trText("Проверки на паузе") : s.busy ? (s.current.title || win.trText("Идёт проверка")) : s.hits.length ? win.trText("Находок: ") + s.hits.length : !s.valid ? win.trText("Проверьте базы") : s.monitor ? win.trText("Мониторинг папок") : win.trText("Проверка по запросу")
                    font.pixelSize: Math.min(29, win.width * .026)
                    font.weight: 650
                    font.letterSpacing: -.8
                }
                Txt {
                    width: parent.width
                    color: (win.light ? "#595060" : "#cfbfc4")
                    text: s.game ? win.trText("В очереди: ") + s.waiting : s.busy ? progressText() : s.hits.length ? win.trText("Изучите отчёт перед изоляцией файлов.") : s.monitor ? win.trText("Новые файлы проверяются после сохранения.") : win.trText("Мониторинг папок выключен.")
                }
                Item {
                    width: 1
                    height: 3
                }
                Row {
                    spacing: 10
                    Btn {
                        primary: true
                        label: s.game ? win.trText("Возобновить") : s.busy ? win.trText("Ход проверки") : s.hits.length ? win.trText("К находкам") : win.trText("Выбрать проверку")
                        onTapped: {
                            if (s.game)
                                run("game", "off");
                            else
                                page = s.hits.length && !s.busy ? 3 : 1;
                        }
                    }
                    Btn {
                        visible: !s.game && !s.busy && !s.hits.length
                        label: win.trText("Быстрая проверка")
                        onTapped: run("quick")
                    }
                }
            }
        }
        RowLayout {
            visible: page === 0
            spacing: 13
            Repeater {
                model: [win.trText("Базы ClamAV"), win.trText("Мониторинг"), win.trText("Карантин")]
                delegate: Panel {
                    required property int index
                    required property string modelData
                    Layout.preferredWidth: 1
                    implicitHeight: 126
                    color: h.hovered ? (win.light ? "#eceef3" : "#28242a") : card
                    border.color: activeFocus ? accent : (win.light ? "#dfdfe7" : "#302d34")
                    Row {
                        spacing: 9
                        x: 18
                        y: 17
                        Image {
                            source: "icons/" + ["clock", "folder", "box"][index] + ".svg"
                            width: 18
                            height: 18
                        }
                        Txt {
                            text: modelData
                            font.pixelSize: 13
                            color: muted
                        }
                    }
                    Image {
                        width: 17
                        height: 17
                        anchors.right: parent.right
                        anchors.rightMargin: 15
                        y: 18
                        source: "icons/arrow.svg"
                        opacity: .75
                    }
                    Txt {
                        x: 18
                        y: 50
                        text: [s.valid ? win.trText("Актуальны") : win.trText("Проверить"), s.game ? win.trText("Пауза") : s.monitor ? win.trText("Включён") : win.trText("Выключен"), s.vault.length ? win.trText("Файлов: ") + s.vault.length : win.trText("Пусто")][index]
                        font.pixelSize: 18
                        font.weight: 600
                    }
                    Txt {
                        x: 18
                        y: 86
                        font.pixelSize: 12
                        color: muted
                        text: [s.db, s.monitor ? win.trText("Папок: ") + (s.folders || []).length : win.trText("Открыть настройки"), win.trText("Находок: ") + s.hits.length][index]
                    }
                    HoverHandler {
                        id: h
                        cursorShape: Qt.PointingHandCursor
                    }
                    TapHandler {
                        onTapped: page = index === 2 ? 3 : 4
                    }
                    activeFocusOnTab: true
                    Keys.onReturnPressed: page = index === 2 ? 3 : 4
                }
            }
        }
        RowLayout {
            visible: (page === 0 && !usbFirst) || page === 2
            Layout.fillWidth: true
            Title {
                text: page === 0 ? win.trText("Последняя проверка") : win.trText("Отчёты")
                Layout.fillWidth: true
            }
            Btn {
                label: page === 0 ? win.trText("Вся история") : win.trText("Папка отчётов")
                onTapped: {
                    if (page === 0)
                        page = 2;
                    else
                        run("logs");
                }
            }
        }
        Line {
            visible: page === 0
            property var last: s.reports[0]
            heading: last ? last.title + "   ·   " + last.status : win.trText("Проверок пока нет")
            detail: last ? last.date + win.trText("     /     Файлов: ") + last.count + win.trText("     /     Предупреждений: ") + (last.errors + (last.skipped || 0)) : win.trText("Результат появится здесь")
            button: last ? win.trText("Отчёт") : ""
            onTapped: details(0)
        }
        ColumnLayout {
            visible: page === 1
            spacing: 14
            Layout.fillHeight: true
            Panel {
                visible: s.busy || s.game
                implicitHeight: 108
                Rectangle {
                    visible: s.busy && !!s.current.total
                    height: 4
                    radius: 2
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.bottom: parent.bottom
                    anchors.margins: 9
                    color: (win.light ? "#e6e6ec" : "#3a343d")
                    Rectangle {
                        height: 4
                        radius: 2
                        color: accent
                        width: parent.width * (s.current.percent || 0) / 100
                        Behavior on width {
                            NumberAnimation {
                                duration: 280
                            }
                        }
                    }
                }
                Column {
                    x: 20
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 5
                    width: parent.width - 190
                    Title {
                        text: s.game ? win.trText("Проверки приостановлены") : s.current.title || win.trText("Запуск проверки")
                    }
                    Txt {
                        color: muted
                        text: s.game ? win.trText("Новые файлы ждут в очереди") : progressText()
                    }
                    Txt {
                        visible: s.busy && !s.game
                        width: parent.width
                        color: (win.light ? "#841833" : "#ffc5c9")
                        font.pixelSize: 12
                        elide: Text.ElideMiddle
                        text: s.current.original || s.current.file || (s.current.count ? win.trText("Обработка файлов…") : win.trText("Загрузка баз и подготовка…"))
                    }
                }
                Btn {
                    anchors.right: parent.right
                    anchors.rightMargin: 16
                    anchors.verticalCenter: parent.verticalCenter
                    label: s.game ? win.trText("Продолжить") : s.legacy ? win.trText("Журнал") : s.download ? win.trText("Настройки") : win.trText("Остановить")
                    onTapped: {
                        if (s.game)
                            run("game", "off");
                        else if (s.legacy)
                            run("legacy");
                        else if (s.download)
                            page = 4;
                        else
                            confirm("stop", "", win.trText("Остановить текущую проверку?"));
                    }
                }
            }
            Panel {
                visible: !s.busy && !s.game && !!s.resume
                implicitHeight: 76
                RowLayout {
                    anchors.fill: parent
                    anchors.margins: 14
                    spacing: 10
                    ColumnLayout {
                        Layout.fillWidth: true
                        Txt {
                            text: win.trText("Незавершённая проверка")
                            font.weight: 600
                        }
                        Txt {
                            Layout.fillWidth: true
                            color: muted
                            elide: Text.ElideMiddle
                            text: s.resumePath || s.resume || ""
                        }
                    }
                    Btn {
                        label: win.trText("Сбросить")
                        onTapped: confirm("discard", "", win.trText("Удалить сохранённый прогресс? Файлы и отчёты останутся на месте."))
                    }
                    Btn {
                        primary: true
                        label: win.trText("Продолжить")
                        onTapped: run("resume")
                    }
                }
            }
            Title {
                text: s.busy ? win.trText("Область следующей проверки") : s.resume && !s.game ? win.trText("Как продолжить") : win.trText("Что проверить?")
            }
            Txt {
                visible: !!s.resume && !s.busy && !s.game
                Layout.fillWidth: true
                color: muted
                wrapMode: Text.WordWrap
                text: win.trText("Veyera заново найдёт файлы и проверит новые, изменённые и пропущенные. После обновления баз проверка начнётся заново.\n\nЧтобы выбрать другую область, сбросьте сохранённый прогресс.")
            }
            Repeater {
                model: s.resume && !s.busy && !s.game ? [] : [win.trText("Быстрая проверка"), win.trText("Полная проверка"), win.trText("Выборочная проверка")]
                delegate: Panel {
                    required property int index
                    required property string modelData
                    implicitHeight: win.height < 700 || s.busy || s.game || s.resume ? 74 : 92
                    color: choice === index ? (win.light ? "#fff1f4" : "#301c23") : hov.hovered ? (win.light ? "#f5f5f8" : "#27252b") : card
                    border.color: choice === index ? "#ed4054" : activeFocus ? accent : (win.light ? "#dddde6" : "#333139")
                    Rectangle {
                        x: 18
                        anchors.verticalCenter: parent.verticalCenter
                        width: 42
                        height: 42
                        radius: 12
                        color: choice === index ? (win.light ? "#ffe9ee" : "#57222d") : (win.light ? "#eeeef2" : "#2d2b32")
                        Image {
                            width: 23
                            height: 23
                            anchors.centerIn: parent
                            source: "icons/" + ["bolt", "pc", "folder"][index] + ".svg"
                        }
                    }
                    Column {
                        x: 78
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 5
                        width: parent.width - 143
                        Txt {
                            text: modelData
                            font.weight: 600
                            font.pixelSize: 16
                        }
                        Txt {
                            width: parent.width
                            color: muted
                            font.pixelSize: 13
                            text: [win.trText("Загрузки, приложения, автозапуск и временные файлы"), win.trText("Доступные системные и личные файлы без /mnt и /media"), win.trText("Файл или папка со всеми вложенными каталогами")][index]
                        }
                    }
                    Rectangle {
                        anchors.right: parent.right
                        anchors.rightMargin: 22
                        anchors.verticalCenter: parent.verticalCenter
                        width: 19
                        height: 19
                        radius: 10
                        color: "transparent"
                        border.width: 2
                        border.color: choice === index ? accent : (win.light ? "#686470" : "#676572")
                        Rectangle {
                            anchors.centerIn: parent
                            width: 9
                            height: 9
                            radius: 5
                            color: accent
                            visible: index === choice
                        }
                    }
                    HoverHandler {
                        id: hov
                        cursorShape: Qt.PointingHandCursor
                    }
                    TapHandler {
                        onTapped: choice = index
                    }
                    activeFocusOnTab: true
                    Keys.onReturnPressed: choice = index
                }
            }
            RowLayout {
                visible: choice === 2 && (!s.resume || s.busy || s.game)
                spacing: 10
                Btn {
                    label: win.trText("Файл")
                    onTapped: file.open()
                }
                Btn {
                    label: win.trText("Папка")
                    onTapped: folder.open()
                }
                Txt {
                    Layout.fillWidth: true
                    elide: Text.ElideMiddle
                    color: muted
                    text: targetPath ? decodeURIComponent(targetPath.replace(/^file:\/\//, "")) : win.trText("Перетащите объект сюда")
                }
            }
            Panel {
                visible: !s.busy && !s.game && !s.resume && choice !== 2
                implicitHeight: 76
                color: (win.light ? "#f3f4f7" : "#17171c")
                RowLayout {
                    anchors.fill: parent
                    anchors.margins: 16
                    spacing: 9
                    Txt {
                        text: win.trText("Нагрузка")
                        Layout.fillWidth: true
                        font.weight: 550
                    }
                    Repeater {
                        model: profiles
                        delegate: Btn {
                            required property int index
                            required property string modelData
                            label: modelData + "  " + [25, 60, 100][index] + "%"
                            primary: s.profile === index
                            onTapped: run("profile", String(index))
                        }
                    }
                }
            }
            Item {
                Layout.fillHeight: true
            }
            RowLayout {
                Layout.fillWidth: true
                Column {
                    spacing: 5
                    Txt {
                        text: s.metrics || win.trText("Профиль: ") + (profiles[s.profile] || win.trText("Стандарт"))
                        font.weight: 550
                    }
                    Txt {
                        text: choice === 2 && targetPath.toLowerCase().endsWith(".appimage") ? win.trText("Запуск из отчёта · 10 минут") : win.trText("Файлы не удаляются автоматически")
                        font.pixelSize: 12
                        color: muted
                    }
                }
                Item {
                    Layout.fillWidth: true
                }
                Btn {
                    visible: imageAction.imageSelected && !s.busy && !s.game && !s.resume
                    label: win.trText("Только сканировать")
                    onTapped: run("custom", targetPath)
                }
                Btn {
                    id: imageAction
                    primary: true
                    property bool imageSelected: choice === 2 && targetPath.toLowerCase().endsWith(".appimage")
                    label: imageSelected && !s.busy && !s.game ? win.trText("Проверить для запуска") : s.busy ? win.trText("Проверка идёт") : s.game ? win.trText("На паузе") : choice === 2 && !targetPath ? win.trText("Выбрать файл") : win.trText("Запустить проверку")
                    visible: !s.resume || s.busy || s.game
                    enabled: !s.busy && !s.game
                    onTapped: {
                        if (choice === 2 && !targetPath)
                            file.open();
                        else
                            run(imageSelected ? "appimage" : ["quick", "full", "custom"][choice], choice === 2 ? targetPath : "");
                    }
                }
            }
        }
        ScrollView {
            id: scroll
            visible: page >= 2
            Layout.fillHeight: true
            Layout.fillWidth: true
            clip: true
            contentWidth: availableWidth
            ColumnLayout {
                width: scroll.availableWidth
                spacing: 12
                Title {
                    visible: page===6
                    text: s.work ? win.trText("Идёт проверка…") : win.trText("Локальные проверки")
                }
                Repeater {
                    model: page===6 ? [
                        ["system",win.trText("Настройки системы"),win.trText("Права доступа, системные файлы и PATH")],
                        ["processes",win.trText("Запущенные процессы"),win.trText("Программы из временных папок или с удалённым файлом")],
                        ["packages",win.trText("Целостность пакетов"),win.trText("Сверка с локальной базой · может занять несколько минут")],
                        ["updates",win.trText("Доступные исправления"),win.trText("По кэшу пакетов, включая обычные обновления в Arch и Debian")]
                    ] : []
                    delegate: Line {
                        required property var modelData
                        heading:modelData[1]
                        detail:modelData[2]
                        enabled:!s.work
                        button:win.trText("Проверить")
                        onTapped:run("audit",modelData[0])
                    }
                }
                Line {
                    visible:page===6
                    heading:win.trText("Контроль системных файлов")
                    detail:win.trText("Изменения ключевых файлов /etc · каждые 15 секунд")
                    button:s.watch_system ? win.trText("Отключить") : win.trText("Включить")
                    onTapped:run("watch_system",s.watch_system ? "off":"on")
                }
                Line {
                    visible:page===6
                    heading:s.yara ? win.trText("YARA · правило активно") : win.trText("Локальное правило YARA")
                    detail:win.trText("Поддерживаемое ClamAV подмножество · до 1 МиБ")
                    enabled:!s.work && !s.busy
                    button:s.yara ? win.trText("Отключить") : win.trText("Загрузить")
                    onTapped:s.yara ? run("yara_off") : ruleFile.open()
                }
                Line {
                    visible:page===6
                    heading:win.trText("Отчёты аудита")
                    detail:win.trText("Изменения могут быть связаны с обычными обновлениями")
                    button:win.trText("События")
                    onTapped:page=5
                }
                Line {
                    visible: page===5
                    heading: win.trText("Поиск по SHA-256")
                    detail: win.trText("VirusTotal · запрос только с вашего согласия")
                    button: s.work ? win.trText("Подождите…") : win.trText("Выбрать файл")
                    enabled: !s.work
                    onTapped: reputationFile.open()
                }
                Panel {
                    visible: (page===5 || page===3) && !!(s.ask && s.ask.path)
                    implicitHeight: 138
                    border.color: accent
                    ColumnLayout {
                        anchors.fill: parent
                        anchors.margins: 16
                        Txt {
                            Layout.fillWidth: true
                            text: win.trText("Решение по находке · ")+(s.ask && s.ask.signature || "")
                            font.weight: 600
                        }
                        Txt {
                            Layout.fillWidth: true
                            text: s.ask && s.ask.path || ""
                            elide: Text.ElideMiddle
                            color: muted
                        }
                        RowLayout {
                            Btn {
                                label: win.trText("В карантин")
                                primary: true
                                onTapped: confirm("isolate",s.ask.path,win.trText("Изолировать файл?\n")+s.ask.path)
                            }
                            Btn {
                                label: win.trText("Оставить")
                                onTapped: run("answer",s.ask.key)
                            }
                        }
                    }
                }
                Title {
                    visible: page===5
                    text: s.unread ? win.trText("Непрочитанных событий · ")+s.unread : win.trText("Журнал безопасности")
                }
                Line {
                    visible: page===5 && !(s.activity||[]).length
                    heading: win.trText("Пока нет событий")
                    detail: win.trText("Здесь появятся проверки, предупреждения и решения")
                }
                Repeater {
                    model: page===5 ? (s.activity||[]) : []
                    delegate: Line {
                        required property var modelData
                        heading: (modelData.unread ? "●   " : "") + modelData.title
                        detail: modelData.date+"   ·   "+modelData.detail
                        border.color: modelData.unread ? (win.light ? "#e8a1b3" : "#763242") : (win.light ? "#dfdfe7" : "#302d34")
                        button: win.trText("Открыть")
                        onTapped: {
                            eventDetail.text=modelData.title+"\n"+modelData.date+"\n\n"+modelData.detail;
                            eventDetail.open();
                        }
                    }
                }
                Repeater {
                    model: page === 2 ? s.reports : []
                    delegate: Line {
                        required property var modelData
                        required property int index
                        heading: modelData.title + "   ·   " + modelData.status
                        detail: modelData.date + win.trText("    /    Файлов: ") + modelData.count + win.trText("    /    Предупреждений: ") + (modelData.errors + (modelData.skipped || 0))
                        button: win.trText("Отчёт")
                        onTapped: details(index)
                    }
                }
                Line {
                    visible: page === 2 && !s.reports.length
                    heading: win.trText("Пока нет отчётов")
                    detail: win.trText("Завершённые проверки появятся здесь")
                }
                Title {
                    visible: page === 3
                    text: win.trText("Обнаружения")
                }
                Repeater {
                    model: page === 3 ? s.hits : []
                    delegate: Line {
                        required property var modelData
                        required property int index
                        heading: modelData.signature
                        detail: modelData.path
                        button: win.trText("Изолировать")
                        onTapped: confirm("isolate", modelData.path, win.trText("Переместить в карантин?\n") + modelData.path)
                    }
                }
                Line {
                    visible: page === 3 && !s.hits.length
                    heading: win.trText("Нет записей об угрозах")
                    detail: win.trText("Здесь отображаются находки из отчётов Veyera")
                }
                Title {
                    visible: page === 3
                    text: win.trText("Изолированные файлы")
                }
                Repeater {
                    model: page === 3 ? s.vault : []
                    delegate: Panel {
                        required property var modelData
                        implicitHeight: 160
                        ColumnLayout {
                            anchors.fill: parent
                            anchors.margins: 16
                            spacing: 5
                            Txt {
                                Layout.fillWidth: true
                                font.weight: 600
                                text: modelData.signature + "   ·   " + ((modelData.identity || [])[2] || 0).toLocaleString(Qt.locale("ru_RU"), "f", 0) + win.trText(" Б   ·   ") + (modelData.isolated || "")
                            }
                            Txt {
                                Layout.fillWidth: true
                                elide: Text.ElideMiddle
                                text: modelData.path
                                color: muted
                            }
                            Txt {
                                Layout.fillWidth: true
                                text: modelData.result ? modelData.last_check + "   ·   " + modelData.result : win.trText("После изоляции не проверялся")
                                font.pixelSize: 13
                                color: muted
                            }
                            RowLayout {
                                spacing: 10
                                enabled: !s.busy
                                Btn {
                                    enabled: !s.game
                                    label: win.trText("Перепроверить")
                                    onTapped: run("vault",modelData.key)
                                }
                                Btn {
                                    label: win.trText("Восстановить")
                                    onTapped: confirm("restore", modelData.key, win.trText("Возможна угроза. Вернуть файл?\n") + modelData.path)
                                }
                                Btn {
                                    label: win.trText("Удалить навсегда")
                                    onTapped: confirm("purge",modelData.key,win.trText("Безвозвратно удалить файл из карантина?\n")+modelData.path)
                                }
                            }
                        }
                    }
                }
                Line {
                    visible: page === 3 && !s.vault.length
                    heading: win.trText("Карантин пуст")
                    detail: win.trText("Veyera не перемещает файлы автоматически")
                }
                Title {
                    visible: page === 4
                    text: win.trText("USB-накопители")
                }
                Panel {
                    visible: page === 4
                    implicitHeight: 108
                    Column {
                        x: 18
                        y: 15
                        spacing: 12
                        Row {
                            spacing: 8
                            Repeater {
                                model: [win.trText("Предлагать проверку"), win.trText("Проверять сразу"), win.trText("Не предлагать")]
                                delegate: Btn {
                                    required property int index
                                    required property string modelData
                                    property string option: ["ask", "auto", "off"][index]
                                    label: modelData
                                    primary: (s.usb || "ask") === option
                                    onTapped: run("usb", option)
                                }
                            }
                        }
                        Txt {
                            color: muted
                            font.pixelSize: 12
                            text: s.usb === "off" ? win.trText("Автопроверка и предложения отключены.") : s.usb === "auto" ? win.trText("После монтирования новые устройства будут проверены по очереди.") : win.trText("Проверка начнётся только после вашего подтверждения.")
                        }
                    }
                }
                Repeater {
                    model: page === 4 ? (s.devices || []) : []
                    delegate: Line {
                        required property var modelData
                        heading: win.trText("Подключён USB-накопитель")
                        detail: modelData.path
                        button: win.trText("Проверить")
                        onTapped: run("usb_start", modelData.id)
                    }
                }
                Title { visible:page===4; text:win.trText("Оформление и обновления") }
                Line {
                    visible:page===4
                    heading:win.trText("Язык интерфейса")
                    detail:win.english ? "English" : "Русский"
                    button:win.english ? "Русский" : "English"
                    onTapped:run("language",win.english ? "ru":"en")
                }
                Line {
                    visible:page===4
                    heading:win.trText("Оформление")
                    detail:win.light ? win.trText("Светлая") : win.trText("Тёмная")
                    button:win.light ? win.trText("Тёмная") : win.trText("Светлая")
                    onTapped:run("light",win.light ? "off":"on")
                }
                Line {
                    visible:page===4
                    heading:win.trText("Проверка обновлений Veyera")
                    detail:win.trText("Раз в сутки через GitHub · без установки")
                    button:s.updates ? win.trText("Отключить") : win.trText("Включить")
                    onTapped:run("updates",s.updates ? "off":"on")
                }
                RowLayout {
                    visible:page===4
                    Txt { Layout.fillWidth:true; text:s.latest ? win.trText("Версия на GitHub · ")+s.latest : "Veyera "+(s.build||"") }
                    Btn { label:win.trText("Проверить сейчас");enabled:!s.work;onTapped:run("check") }
                    Btn { label:"GitHub";onTapped:run("project") }
                }
                Line {
                    visible: page===4
                    heading: win.trText("Самодиагностика")
                    detail: s.metrics || win.trText("Движок, базы, службы и тестовая сигнатура")
                    button:win.trText("Проверить")
                    enabled: !s.work
                    onTapped: run("health")
                }
                Title {
                    visible: page===4
                    text: win.trText("Контроль изменений")
                }
                Repeater {
                    model: page===4 ? [
                        ["adaptive",win.trText("Адаптивная нагрузка"),win.trText("Замедлять сканер при загрузке процессора выше 75%")],
                        ["battery",win.trText("Пауза при работе от батареи"),win.trText("Возобновлять проверку при подключении питания")],
                        ["extended",win.trText("Расширенный кэш"),win.trText("Умная проверка также для USB, полной и выборочной")],
                        ["burst",win.trText("Массовые изменения"),win.trText("30 разных файлов за 10 секунд в папках мониторинга")],
                        ["startup",win.trText("Автозагрузка"),win.trText("Изменения ярлыков и служб systemd · каждые 15 секунд")],
                        ["analysis",win.trText("Анализ файлов"),win.trText("Признаки риска в программах и скриптах · без автоизоляции")]
                    ] : []
                    delegate: Line {
                        required property var modelData
                        heading: modelData[1]
                        detail: modelData[2]
                        button: s[modelData[0]] ? win.trText("Отключить") : win.trText("Включить")
                        onTapped: run(modelData[0],s[modelData[0]] ? "off":"on")
                    }
                }
                Title {
                    visible: page===4
                    text: win.trText("При обнаружении угрозы ClamAV")
                }
                Panel {
                    visible: page===4
                    implicitHeight: 105
                    Column {
                        x:16
                        y:14
                        spacing:10
                        Row {
                            spacing:8
                            Repeater {
                                model: [win.trText("Уведомить"),win.trText("Спросить"),win.trText("В карантин")]
                                delegate: Btn {
                                    required property int index
                                    required property string modelData
                                    property string option: ["notify","ask","quarantine"][index]
                                    label:modelData
                                    primary: option===(s.reaction||"notify")
                                    onTapped: {
                                        if(index===2)
                                            confirm("reaction",option,win.trText("Автоматически перемещать находки ClamAV из папок мониторинга в карантин? Возможны ложные срабатывания."));
                                        else
                                            run("reaction",option);
                                    }
                                }
                            }
                        }
                        Txt {
                            color:muted
                            font.pixelSize:12
                            text: win.trText("Автоизоляция действует только при фоновой проверке папок")
                        }
                    }
                }
                Title {
                    visible: page === 4
                    text: win.trText("Проверки и исключения")
                }
                Line {
                    visible: page === 4
                    heading: win.trText("Умная проверка")
                    detail: win.trText("Пропускать неизменённые файлы при фоновой и быстрой проверке")
                    button: s.smart ? win.trText("Выключить") : win.trText("Включить")
                    onTapped: run("smart", s.smart ? "off" : "on")
                }
                Panel {
                    visible: page === 4
                    implicitHeight: 76
                    RowLayout {
                        anchors.fill: parent
                        anchors.margins: 17
                        spacing: 10
                        Column {
                            Layout.fillWidth: true
                            spacing: 4
                            Txt {
                                text: win.trText("Исключения")
                                font.weight: 600
                            }
                            Txt {
                                text: win.trText("Не влияет на системную защиту и перепроверку карантина")
                                color: muted
                                font.pixelSize: 12
                            }
                        }
                        Btn {
                            label: win.trText("+ Файл")
                            onTapped: excludeFile.open()
                        }
                        Btn {
                            label: win.trText("+ Папка")
                            onTapped: excludeFolder.open()
                        }
                    }
                }
                Repeater {
                    model: page === 4 ? (s.exclude || []) : []
                    delegate: Line {
                        required property string modelData
                        heading: win.trText("Исключено из проверки")
                        detail: modelData
                        button: win.trText("Убрать")
                        onTapped: run("remove", modelData)
                    }
                }
                Title {
                    visible: page === 4
                    text: win.trText("Фоновая работа")
                }
                Line {
                    visible: page === 4
                    heading: win.trText("Автоматическая пауза в играх")
                    detail: s.detected ? win.trText("Игра обнаружена. Проверки приостановлены.") : s.gameInstalled ? win.trText("Распознавать игры Steam и GameMode") : win.trText("Распознавать запуски Steam. Дополнительно поддерживается GameMode.")
                    button: s.game_auto ? win.trText("Выключить") : win.trText("Включить")
                    onTapped: run("game_auto", s.game_auto ? "off" : "on")
                }
                Line {
                    visible: page === 4
                    heading: win.trText("Сворачивать в системный трей")
                    detail: s.trayAvailable ? win.trText("Закрытие окна оставит значок в трее") : win.trText("Трей недоступен. Закрытие окна завершит интерфейс.")
                    button: s.tray ? win.trText("Выключить") : win.trText("Включить")
                    onTapped: run("tray", s.tray ? "off" : "on")
                }
                Title {
                    visible: page === 4
                    text: win.trText("Фоновая проверка")
                }
                Line {
                    visible: page === 4
                    heading: s.monitor ? s.failedFolders ? win.trText("Недоступно папок: ")+s.failedFolders : win.trText("Мониторинг включён") : win.trText("Мониторинг выключен")
                    detail: win.trText("После записи или перемещения файла · без блокировки открытия")
                    button: s.monitor ? win.trText("Отключить") : win.trText("Включить")
                    onTapped: {
                        if (s.monitor)
                            confirm("guard", "off", win.trText("Выключить мониторинг и очистить очередь? Сами файлы останутся на месте."));
                        else
                            run("guard", "on");
                    }
                }
                Line {
                    visible: page === 4
                    heading: win.trText("Папки для проверки")
                    detail: win.trText("При добавлении папки уже существующие файлы не проверяются")
                    button: win.trText("Добавить")
                    onTapped: watchFolder.open()
                }
                Repeater {
                    model: page === 4 ? (s.folders || []) : []
                    delegate: Line {
                        required property string modelData
                        heading: modelData
                        detail: s.recursive ? win.trText("Включая подпапки") : win.trText("Только эта папка")
                        button: (s.folders || []).length > 1 ? win.trText("Убрать") : ""
                        onTapped: run("folder_remove",modelData)
                    }
                }
                Line {
                    visible: page === 4
                    heading: win.trText("Вложенные папки")
                    detail: win.trText("Для всех папок мониторинга · без перехода по ссылкам")
                    button: s.recursive ? win.trText("Отключить") : win.trText("Включить")
                    onTapped: run("recursive",s.recursive ? "off" : "on")
                }
                Title {
                    visible: page === 4
                    text: win.trText("Системная защита при открытии")
                }
                Line {
                    visible: page === 4
                    heading: s.onAccess ? win.trText("Службы ClamAV запущены") : win.trText("Системная защита не активна")
                    detail: win.trText("Отдельные службы · постоянно в памяти · без игровой паузы")
                    enabled: !s.work
                    button: s.work ? win.trText("Подождите…") : s.onAccess ? win.trText("Отключить") : win.trText("Включить")
                    onTapped: confirm("polkit",s.onAccess ? "off":"on",s.onAccess ? win.trText("Остановить системную защиту Veyera и отключить её автозапуск?") : win.trText("Настроить системные службы через Polkit? Будут записаны конфигурация Veyera и две службы с автозапуском. Может потребоваться несколько подтверждений. Включая подпапки до 512 МиБ на файл.\n")+(s.folders||[]).join("\n"))
                }
                Line {
                    visible: page===4
                    heading: win.trText("Ручная настройка")
                    detail: win.trText("Скопировать команду для проверки в терминале")
                    button: win.trText("Скопировать")
                    onTapped: confirm("access",s.onAccess ? "off" : "on",s.onAccess ? win.trText("Скопировать команду остановки системной защиты Veyera?") : win.trText("Скопировать команду для терминала? Нужны права администратора. ClamAV будет блокировать обнаруженные угрозы при открытии файлов до 512 МиБ. Список папок фиксируется при настройке и включает подпапки.\n")+(s.folders || []).join("\n"))
                }
                Title {
                    visible: page === 4
                    text: win.trText("Производительность")
                }
                Panel {
                    visible: page === 4
                    implicitHeight: 108
                    Column {
                        x: 18
                        y: 15
                        spacing: 12
                        Row {
                            spacing: 8
                            Repeater {
                                model: profiles
                                delegate: Btn {
                                    required property int index
                                    required property string modelData
                                    label: modelData + "  " + [25, 60, 100][index] + "%"
                                    primary: s.profile === index
                                    onTapped: run("profile", String(index))
                                }
                            }
                        }
                        Txt {
                            text: win.trText("Лимит одного ядра CPU. В игровом режиме сканирование приостанавливается.")
                            color: muted
                            font.pixelSize: 12
                        }
                    }
                }
                Panel {
                    visible: page === 4
                    implicitHeight: 108
                    Column {
                        x: 18
                        y: 15
                        spacing: 12
                        Row {
                            spacing: 8
                            Repeater {
                                model: [0, 3, 4, 6]
                                delegate: Btn {
                                    required property int modelData
                                    label: modelData ? modelData + win.trText(" ГиБ") : win.trText("Без лимита")
                                    primary: s.ram === modelData
                                    enabled: !s.busy
                                    onTapped: run("ram", String(modelData))
                                }
                            }
                        }
                        Txt {
                            font.pixelSize: 12
                            color: muted
                            text: s.busy ? win.trText("Лимит памяти можно менять после проверки.") : win.trText("Лимит памяти сканера. При превышении система может прервать проверку.")
                        }
                    }
                }
                Title {
                    visible: page === 4
                    text: win.trText("Антивирусные базы")
                }
                Line {
                    visible: page === 4
                    heading: s.auto ? win.trText("FreshClam работает") : win.trText("Служба FreshClam не запущена")
                    detail: win.trText("Дата базы: ") + s.db
                    button: s.auto ? win.trText("Проверить статус") : win.trText("Копировать команду")
                    onTapped: run(s.auto ? "refresh" : "copy")
                }
                Title {
                    visible: page === 4
                    text: win.trText("Расписание")
                }
                Line {
                    visible: page === 4
                    heading: win.trText("Быстрая проверка по дням недели")
                    detail: s.hour < 0 ? win.trText("Расписание выключено") : (s.days||[]).map(d=>[win.trText("Пн"),win.trText("Вт"),win.trText("Ср"),win.trText("Чт"),win.trText("Пт"),win.trText("Сб"),win.trText("Вс")][d]).join(" ")+" · "+s.hour+":"+String(s.minute||0).padStart(2,"0")
                    button: s.hour < 0 ? win.trText("Включить") : win.trText("Отключить")
                    onTapped: run("schedule", s.hour < 0 ? timerSpec : "-1|0|")
                }
                Row {
                    visible: page===4
                    spacing: 6
                    Repeater {
                        model: [win.trText("Пн"),win.trText("Вт"),win.trText("Ср"),win.trText("Чт"),win.trText("Пт"),win.trText("Сб"),win.trText("Вс")]
                        delegate: Btn {
                            required property string modelData
                            required property int index
                            label:modelData
                            primary:selectedDays.includes(index)
                            onTapped:selectedDays=primary ? selectedDays.filter(d=>d!==index) : selectedDays.concat([index])
                        }
                    }
                }
                RowLayout {
                    visible: page===4
                    spacing: 9
                    Txt {
                        text: win.trText("Час")
                        color: muted
                    }
                    Btn {
                        label: "−"
                        onTapped: hr.value = (hr.value + 23) % 24
                    }
                    Txt {
                        id: hr
                        property int value: s.hour >= 0 ? s.hour : 12
                        text: String(value).padStart(2, "0")
                        font.weight: 600
                    }
                    Btn {
                        label: "+"
                        onTapped: hr.value = (hr.value + 1) % 24
                    }
                    Txt { text: win.trText("Мин") }
                    Btn { label:"−"; onTapped:minutes.value=(minutes.value+59)%60 }
                    Txt { id:minutes; property int value:s.minute||0; text:String(value).padStart(2,"0") }
                    Btn { label:"+"; onTapped:minutes.value=(minutes.value+1)%60 }
                    Btn {
                        label: s.hour >= 0 ? win.trText("Применить") : win.trText("Включить")
                        onTapped: run("schedule", timerSpec)
                    }
                }
                Line {
                    visible: page === 4
                    heading: win.trText("Низкий приоритет")
                    detail: win.trText("Сканер выгружается после проверки. На паузе базы остаются в памяти.")
                }
            }
        }
        Item {
            Layout.fillHeight: true
            visible: page === 0
        }
    }
    DropArea {
        anchors.fill: parent
        onDropped: drop => {
            if (drop.hasUrls && drop.urls.length === 1)
                selectPath(drop.urls[0]);
            else
                toast.show(win.trText("Выберите один объект"));
        }
    }
    Rectangle {
        id: toast
        visible: false
        radius: 12
        color: (win.light ? "#ffe9ee" : "#493039")
        width: Math.min(win.width - 60, notice.implicitWidth + 36)
        height: notice.height + 26
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 22
        function show(msg) {
            notice.text = msg;
            visible = true;
            hide.restart();
        }
        Txt {
            id: notice
            anchors.centerIn: parent
            width: Math.min(implicitWidth, win.width - 96)
            wrapMode: Text.Wrap
            maximumLineCount: 4
        }
        Timer {
            id: hide
            interval: 5000
            onTriggered: toast.visible = false
        }
    }
    Connections {
        target: api
        function onMessage(text) {
            toast.show(text);
        }
    }
}
