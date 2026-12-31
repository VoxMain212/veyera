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
    color: "#101014"
    property var s: api.state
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
            return "Подготовка  ·  Найдено: " + (c.total + c.cached) + "  ·  " + now;
        if (!c.total)
            return now + "  ·  Файлов: " + (c.count || 0) + "  ·  Находок: " + (c.hits || []).length;
        return c.percent + "%   ·   " + c.done + " / " + c.total + "   ·   " + now + (c.eta >= 0 ? "   ·   Осталось ≈ " + duration(c.eta) : "");
    }
    FileDialog {
        id: excludeFile
        title: "Исключить файл"
        onAccepted: confirm("add", selectedFile.toString(), "Исключить файл из проверок Veyera? Системная защита останется без изменений.")
    }
    FolderDialog {
        id: excludeFolder
        title: "Исключить папку"
        onAccepted: confirm("add", selectedFolder.toString(), "Исключить папку из проверок Veyera? Системная защита останется без изменений.")
    }
    FolderDialog {
        id: watchFolder
        title: "Добавить папку в мониторинг"
        onAccepted: run("folder_add", selectedFolder.toString())
    }
    FileDialog {
        id: reputationFile
        title: "Выберите файл для поиска по SHA-256"
        onAccepted: confirm("vt", selectedFile.toString(), "Открыть VirusTotal в браузере? Сервис получит SHA-256, по которому можно определить известный ему файл. Содержимое и путь Veyera не отправляет.\n"+selectedFile.toString())
    }
    FileDialog {
        id: ruleFile
        title: "Загрузить локальное правило YARA"
        nameFilters: ["YARA (*.yar *.yara)"]
        onAccepted: confirm("rule",selectedFile.toString(),"Доверяете источнику? Правило заменит предыдущее и будет применяться в следующих проверках ClamAV.")
    }
    function selectPath(url) {
        targetPath = url.toString();
        choice = 2;
        page = 1;
    }
    onPageChanged: if (scroll)
        scroll.contentItem.contentY = 0
    property var titles: ["Обзор", "Проверка", "История", "Карантин", "Настройки", "События", "Аудит"]
    property color accent: "#ff586c"
    property color muted: "#aaa7b3"
    property color card: "#1c1c22"
    property var profiles: ["Экономный", "Баланс", "Быстрый"]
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
            border.color: "#3b3940"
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
                    label: "Закрыть"
                    onTapped: summary.close()
                }
            }
            Txt {
                text: (summary.entry.status || "") + "   ·   " + (summary.entry.date || "")
                color: summary.entry.hits?.length || summary.entry.errors ? "#ffbb86" : "#f4f4f6"
            }
            Txt {
                text: "Файлов: " + summary.entry.count + "     Время: " + summary.entry.seconds + " с     Предупреждений: " + summary.entry.errors
            }
            ScrollView {
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                TextArea {
                    readOnly: true
                    selectByMouse: true
                    wrapMode: TextEdit.WrapAnywhere
                    color: "#d5dfe9"
                    font.pixelSize: 14
                    textFormat: TextEdit.PlainText
                    background: Rectangle {
                        radius: 10
                        color: "#131317"
                    }
                    padding: 14
                    text: ((summary.entry.analysis||[]).length ? "Признаки риска · требуют проверки\n"+summary.entry.analysis.join("\n")+"\n\n" : "") + (summary.entry.original ? "Исходный путь: " + summary.entry.original + "\n" : "") + "Проверено ранее: " + (summary.entry.resumed || 0) + "   ·   Из кэша: " + (summary.entry.cached || 0) + "   ·   Исключено: " + (summary.entry.omitted || 0) + "\n" + (summary.entry.exceptions || []).join("\n") + "\n\nОбласть проверки\n" + (summary.entry.paths || []).join("\n") + "\n\nОбнаружения\n" + ((summary.entry.hits || []).map(h => h.signature + "  ·  " + h.path).join("\n") || "Нет записей") + "\n\nНедоступно при обходе: " + (summary.entry.skipped || 0) + "\n" + (summary.entry.unavailable || []).join("\n") + "\n\nЗакрытые каталоги служб вне области проверки: " + (summary.entry.excluded || []).length + "\n" + (summary.entry.excluded || []).join("\n") + "\n\nПредупреждения (до 30)\n" + ((summary.entry.warnings || []).join("\n") || "Нет записей")
                }
            }
            Btn {
                visible: !!summary.entry.appimage
                enabled: !s.busy && !s.game
                label: "Запустить AppImage"
                primary: true
                onTapped: {
                    summary.close();
                    confirm("launch",summary.entry.key,"Запустить программу с правами вашего пользователя? Проверка не гарантирует безопасность. Продолжайте только для доверенного источника.\n"+summary.entry.paths[0]);
                }
            }
            Btn {
                visible: summary.entry.mode !== "vault" && (summary.entry.retry || []).length > 0
                enabled: !s.busy && !s.game
                label: "Повторить с повышенными лимитами"
                onTapped: {
                    run("retry", summary.entry.key);
                    summary.close();
                    page = 1;
                }
            }
            Btn {
                visible: summary.entry.mode !== "vault" && (summary.entry.hits || []).length > 0
                label: "Перейти к находкам"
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
        color: "#f7f5f8"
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
        color: primary ? (hover.hovered ? "#ff5169" : "#df2442") : (hover.hovered ? "#433942" : "#302d35")
        opacity: enabled ? 1 : .48
        Txt {
            id: caption
            anchors.centerIn: parent
            text: parent.label
            color: parent.primary ? "#ffffff" : "#edf4ff"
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
        border.color: "#302d34"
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
        title: "Выберите файл"
        onAccepted: selectPath(selectedFile)
    }
    FolderDialog {
        id: folder
        title: "Выберите папку"
        onAccepted: selectPath(selectedFolder)
    }
    MessageDialog {
        id: eventDetail
        title: "Событие Veyera"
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
        color: "#16161a"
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
                    color: page === index ? "#3e1d27" : nav.hovered ? "#27262b" : "transparent"
                    Row {
                        anchors.verticalCenter: parent.verticalCenter
                        x: 16
                        spacing: 13
                        Image {
                            width: 20
                            height: 20
                            source: "icons/" + ["home", "scan", "clock", "box", "settings", "radar", "pc"][index] + ".svg"
                        }
                        Txt {
                            text: modelData + (index===5 && s.unread ? "  ·  "+s.unread : "")
                            color: page === index ? accent : "#c3bfc9"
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
                text: "Veyera  0.8.0   /   Linux"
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
                label: "Прочитать все"
                onTapped: run("read")
            }
            Btn {
                label: s.batteryPaused ? "Пауза · батарея" : s.detected ? "Игра  ·  Пауза" : s.game ? "Игровой режим   •   Вкл" : "Игровой режим"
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
                        text: "Проверить USB-накопитель?"
                    }
                    Txt {
                        text: usbFirst?.path || ""
                        width: parent.width
                        color: muted
                        elide: Text.ElideMiddle
                    }
                }
                Btn {
                    label: "Пропустить"
                    onTapped: run("usb_ignore", usbFirst.id)
                }
                Btn {
                    label: "Проверить"
                    primary: true
                    enabled: !s.busy && !s.game
                    onTapped: run("usb_start", usbFirst.id)
                }
            }
        }
        Panel {
            visible: page === 0
            Layout.preferredHeight: Math.max(206, Math.min(260, win.height * .315))
            border.color: "#54242f"
            gradient: Gradient {
                orientation: Gradient.Horizontal
                GradientStop {
                    position: 0
                    color: "#25191e"
                }
                GradientStop {
                    position: 1
                    color: "#47101e"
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
                        text: s.game ? "ИГРОВОЙ РЕЖИМ" : s.busy ? "СКАНИРОВАНИЕ" : s.hits.length ? "ТРЕБУЕТСЯ ВНИМАНИЕ" : "СОСТОЯНИЕ ЗАЩИТЫ"
                        font.pixelSize: 11
                        font.weight: 650
                        font.letterSpacing: 1.55
                        color: "#ff98a4"
                    }
                }
                Txt {
                    width: parent.width
                    text: s.game ? "Проверки на паузе" : s.busy ? (s.current.title || "Идёт проверка") : s.hits.length ? "Находок: " + s.hits.length : !s.valid ? "Проверьте базы" : s.monitor ? "Мониторинг папок" : "Проверка по запросу"
                    font.pixelSize: Math.min(29, win.width * .026)
                    font.weight: 650
                    font.letterSpacing: -.8
                }
                Txt {
                    width: parent.width
                    color: "#cfbfc4"
                    text: s.game ? "В очереди: " + s.waiting : s.busy ? progressText() : s.hits.length ? "Изучите отчёт перед изоляцией файлов." : s.monitor ? "Новые файлы проверяются после сохранения." : "Мониторинг папок выключен."
                }
                Item {
                    width: 1
                    height: 3
                }
                Row {
                    spacing: 10
                    Btn {
                        primary: true
                        label: s.game ? "Возобновить" : s.busy ? "Ход проверки" : s.hits.length ? "К находкам" : "Выбрать проверку"
                        onTapped: {
                            if (s.game)
                                run("game", "off");
                            else
                                page = s.hits.length && !s.busy ? 3 : 1;
                        }
                    }
                    Btn {
                        visible: !s.game && !s.busy && !s.hits.length
                        label: "Быстрая проверка"
                        onTapped: run("quick")
                    }
                }
            }
        }
        RowLayout {
            visible: page === 0
            spacing: 13
            Repeater {
                model: ["Базы ClamAV", "Мониторинг", "Карантин"]
                delegate: Panel {
                    required property int index
                    required property string modelData
                    Layout.preferredWidth: 1
                    implicitHeight: 126
                    color: h.hovered ? "#28242a" : card
                    border.color: activeFocus ? accent : "#302d34"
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
                        text: [s.valid ? "Актуальны" : "Проверить", s.game ? "Пауза" : s.monitor ? "Включён" : "Выключен", s.vault.length ? "Файлов: " + s.vault.length : "Пусто"][index]
                        font.pixelSize: 18
                        font.weight: 600
                    }
                    Txt {
                        x: 18
                        y: 86
                        font.pixelSize: 12
                        color: muted
                        text: [s.db, s.monitor ? "Папок: " + (s.folders || []).length : "Открыть настройки", "Находок: " + s.hits.length][index]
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
                text: page === 0 ? "Последняя проверка" : "Отчёты"
                Layout.fillWidth: true
            }
            Btn {
                label: page === 0 ? "Вся история" : "Папка отчётов"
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
            heading: last ? last.title + "   ·   " + last.status : "Проверок пока нет"
            detail: last ? last.date + "     /     Файлов: " + last.count + "     /     Предупреждений: " + (last.errors + (last.skipped || 0)) : "Результат появится здесь"
            button: last ? "Отчёт" : ""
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
                    color: "#3a343d"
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
                        text: s.game ? "Проверки приостановлены" : s.current.title || "Запуск проверки"
                    }
                    Txt {
                        color: muted
                        text: s.game ? "Новые файлы ждут в очереди" : progressText()
                    }
                    Txt {
                        visible: s.busy && !s.game
                        width: parent.width
                        color: "#ffc5c9"
                        font.pixelSize: 12
                        elide: Text.ElideMiddle
                        text: s.current.original || s.current.file || (s.current.count ? "Обработка файлов…" : "Загрузка баз и подготовка…")
                    }
                }
                Btn {
                    anchors.right: parent.right
                    anchors.rightMargin: 16
                    anchors.verticalCenter: parent.verticalCenter
                    label: s.game ? "Продолжить" : s.legacy ? "Журнал" : s.download ? "Настройки" : "Остановить"
                    onTapped: {
                        if (s.game)
                            run("game", "off");
                        else if (s.legacy)
                            run("legacy");
                        else if (s.download)
                            page = 4;
                        else
                            confirm("stop", "", "Остановить текущую проверку?");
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
                            text: "Незавершённая проверка"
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
                        label: "Сбросить"
                        onTapped: confirm("discard", "", "Удалить сохранённый прогресс? Файлы и отчёты останутся на месте.")
                    }
                    Btn {
                        primary: true
                        label: "Продолжить"
                        onTapped: run("resume")
                    }
                }
            }
            Title {
                text: s.busy ? "Область следующей проверки" : s.resume && !s.game ? "Как продолжить" : "Что проверить?"
            }
            Txt {
                visible: !!s.resume && !s.busy && !s.game
                Layout.fillWidth: true
                color: muted
                wrapMode: Text.WordWrap
                text: "Veyera заново найдёт файлы и проверит новые, изменённые и пропущенные. После обновления баз проверка начнётся заново.\n\nЧтобы выбрать другую область, сбросьте сохранённый прогресс."
            }
            Repeater {
                model: s.resume && !s.busy && !s.game ? [] : ["Быстрая проверка", "Полная проверка", "Выборочная проверка"]
                delegate: Panel {
                    required property int index
                    required property string modelData
                    implicitHeight: win.height < 700 || s.busy || s.game || s.resume ? 74 : 92
                    color: choice === index ? "#301c23" : hov.hovered ? "#27252b" : card
                    border.color: choice === index ? "#ed4054" : activeFocus ? accent : "#333139"
                    Rectangle {
                        x: 18
                        anchors.verticalCenter: parent.verticalCenter
                        width: 42
                        height: 42
                        radius: 12
                        color: choice === index ? "#57222d" : "#2d2b32"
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
                            text: ["Загрузки, приложения, автозапуск и временные файлы", "Доступные системные и личные файлы без /mnt и /media", "Файл или папка со всеми вложенными каталогами"][index]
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
                        border.color: choice === index ? accent : "#676572"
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
                    label: "Файл"
                    onTapped: file.open()
                }
                Btn {
                    label: "Папка"
                    onTapped: folder.open()
                }
                Txt {
                    Layout.fillWidth: true
                    elide: Text.ElideMiddle
                    color: muted
                    text: targetPath ? decodeURIComponent(targetPath.replace(/^file:\/\//, "")) : "Перетащите объект сюда"
                }
            }
            Panel {
                visible: !s.busy && !s.game && !s.resume && choice !== 2
                implicitHeight: 76
                color: "#17171c"
                RowLayout {
                    anchors.fill: parent
                    anchors.margins: 16
                    spacing: 9
                    Txt {
                        text: "Нагрузка"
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
                        text: s.metrics || "Профиль: " + (profiles[s.profile] || "Стандарт")
                        font.weight: 550
                    }
                    Txt {
                        text: choice === 2 && targetPath.toLowerCase().endsWith(".appimage") ? "Запуск из отчёта · 10 минут" : "Файлы не удаляются автоматически"
                        font.pixelSize: 12
                        color: muted
                    }
                }
                Item {
                    Layout.fillWidth: true
                }
                Btn {
                    visible: imageAction.imageSelected && !s.busy && !s.game && !s.resume
                    label: "Только сканировать"
                    onTapped: run("custom", targetPath)
                }
                Btn {
                    id: imageAction
                    primary: true
                    property bool imageSelected: choice === 2 && targetPath.toLowerCase().endsWith(".appimage")
                    label: imageSelected && !s.busy && !s.game ? "Проверить для запуска" : s.busy ? "Проверка идёт" : s.game ? "На паузе" : choice === 2 && !targetPath ? "Выбрать файл" : "Запустить проверку"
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
                    text: s.work ? "Идёт проверка…" : "Локальные проверки"
                }
                Repeater {
                    model: page===6 ? [
                        ["system","Настройки системы","Права доступа, системные файлы и PATH"],
                        ["processes","Запущенные процессы","Программы из временных папок или с удалённым файлом"],
                        ["packages","Целостность пакетов","Сверка с локальной базой · может занять несколько минут"],
                        ["updates","Доступные исправления","По кэшу пакетов, включая обычные обновления в Arch и Debian"]
                    ] : []
                    delegate: Line {
                        required property var modelData
                        heading:modelData[1]
                        detail:modelData[2]
                        enabled:!s.work
                        button:"Проверить"
                        onTapped:run("audit",modelData[0])
                    }
                }
                Line {
                    visible:page===6
                    heading:"Контроль системных файлов"
                    detail:"Изменения ключевых файлов /etc · каждые 15 секунд"
                    button:s.watch_system ? "Отключить" : "Включить"
                    onTapped:run("watch_system",s.watch_system ? "off":"on")
                }
                Line {
                    visible:page===6
                    heading:s.yara ? "YARA · правило активно" : "Локальное правило YARA"
                    detail:"Поддерживаемое ClamAV подмножество · до 1 МиБ"
                    enabled:!s.work && !s.busy
                    button:s.yara ? "Отключить" : "Загрузить"
                    onTapped:s.yara ? run("yara_off") : ruleFile.open()
                }
                Line {
                    visible:page===6
                    heading:"Отчёты аудита"
                    detail:"Изменения могут быть связаны с обычными обновлениями"
                    button:"События"
                    onTapped:page=5
                }
                Line {
                    visible: page===5
                    heading: "Поиск по SHA-256"
                    detail: "VirusTotal · запрос только с вашего согласия"
                    button: s.work ? "Подождите…" : "Выбрать файл"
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
                            text: "Решение по находке · "+(s.ask && s.ask.signature || "")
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
                                label: "В карантин"
                                primary: true
                                onTapped: confirm("isolate",s.ask.path,"Изолировать файл?\n"+s.ask.path)
                            }
                            Btn {
                                label: "Оставить"
                                onTapped: run("answer",s.ask.key)
                            }
                        }
                    }
                }
                Title {
                    visible: page===5
                    text: s.unread ? "Непрочитанных событий · "+s.unread : "Журнал безопасности"
                }
                Line {
                    visible: page===5 && !(s.activity||[]).length
                    heading: "Пока нет событий"
                    detail: "Здесь появятся проверки, предупреждения и решения"
                }
                Repeater {
                    model: page===5 ? (s.activity||[]) : []
                    delegate: Line {
                        required property var modelData
                        heading: (modelData.unread ? "●   " : "") + modelData.title
                        detail: modelData.date+"   ·   "+modelData.detail
                        border.color: modelData.unread ? "#763242" : "#302d34"
                        button: "Открыть"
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
                        detail: modelData.date + "    /    Файлов: " + modelData.count + "    /    Предупреждений: " + (modelData.errors + (modelData.skipped || 0))
                        button: "Отчёт"
                        onTapped: details(index)
                    }
                }
                Line {
                    visible: page === 2 && !s.reports.length
                    heading: "Пока нет отчётов"
                    detail: "Завершённые проверки появятся здесь"
                }
                Title {
                    visible: page === 3
                    text: "Обнаружения"
                }
                Repeater {
                    model: page === 3 ? s.hits : []
                    delegate: Line {
                        required property var modelData
                        required property int index
                        heading: modelData.signature
                        detail: modelData.path
                        button: "Изолировать"
                        onTapped: confirm("isolate", modelData.path, "Переместить в карантин?\n" + modelData.path)
                    }
                }
                Line {
                    visible: page === 3 && !s.hits.length
                    heading: "Нет записей об угрозах"
                    detail: "Здесь отображаются находки из отчётов Veyera"
                }
                Title {
                    visible: page === 3
                    text: "Изолированные файлы"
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
                                text: modelData.signature + "   ·   " + ((modelData.identity || [])[2] || 0).toLocaleString(Qt.locale("ru_RU"), "f", 0) + " Б   ·   " + (modelData.isolated || "")
                            }
                            Txt {
                                Layout.fillWidth: true
                                elide: Text.ElideMiddle
                                text: modelData.path
                                color: muted
                            }
                            Txt {
                                Layout.fillWidth: true
                                text: modelData.result ? modelData.last_check + "   ·   " + modelData.result : "После изоляции не проверялся"
                                font.pixelSize: 13
                                color: muted
                            }
                            RowLayout {
                                spacing: 10
                                enabled: !s.busy
                                Btn {
                                    enabled: !s.game
                                    label: "Перепроверить"
                                    onTapped: run("vault",modelData.key)
                                }
                                Btn {
                                    label: "Восстановить"
                                    onTapped: confirm("restore", modelData.key, "Возможна угроза. Вернуть файл?\n" + modelData.path)
                                }
                                Btn {
                                    label: "Удалить навсегда"
                                    onTapped: confirm("purge",modelData.key,"Безвозвратно удалить файл из карантина?\n"+modelData.path)
                                }
                            }
                        }
                    }
                }
                Line {
                    visible: page === 3 && !s.vault.length
                    heading: "Карантин пуст"
                    detail: "Veyera не перемещает файлы автоматически"
                }
                Title {
                    visible: page === 4
                    text: "USB-накопители"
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
                                model: ["Предлагать проверку", "Проверять сразу", "Не предлагать"]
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
                            text: s.usb === "off" ? "Автопроверка и предложения отключены." : s.usb === "auto" ? "После монтирования новые устройства будут проверены по очереди." : "Проверка начнётся только после вашего подтверждения."
                        }
                    }
                }
                Repeater {
                    model: page === 4 ? (s.devices || []) : []
                    delegate: Line {
                        required property var modelData
                        heading: "Подключён USB-накопитель"
                        detail: modelData.path
                        button: "Проверить"
                        onTapped: run("usb_start", modelData.id)
                    }
                }
                Line {
                    visible: page===4
                    heading: "Самодиагностика"
                    detail: s.metrics || "Движок, базы, службы и тестовая сигнатура"
                    button:"Проверить"
                    enabled: !s.work
                    onTapped: run("health")
                }
                Title {
                    visible: page===4
                    text: "Контроль изменений"
                }
                Repeater {
                    model: page===4 ? [
                        ["adaptive","Адаптивная нагрузка","Замедлять сканер при загрузке процессора выше 75%"],
                        ["battery","Пауза при работе от батареи","Возобновлять проверку при подключении питания"],
                        ["extended","Расширенный кэш","Умная проверка также для USB, полной и выборочной"],
                        ["burst","Массовые изменения","30 разных файлов за 10 секунд в папках мониторинга"],
                        ["startup","Автозагрузка","Изменения ярлыков и служб systemd · каждые 15 секунд"],
                        ["analysis","Анализ файлов","Признаки риска в программах и скриптах · без автоизоляции"]
                    ] : []
                    delegate: Line {
                        required property var modelData
                        heading: modelData[1]
                        detail: modelData[2]
                        button: s[modelData[0]] ? "Отключить" : "Включить"
                        onTapped: run(modelData[0],s[modelData[0]] ? "off":"on")
                    }
                }
                Title {
                    visible: page===4
                    text: "При обнаружении угрозы ClamAV"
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
                                model: ["Уведомить","Спросить","В карантин"]
                                delegate: Btn {
                                    required property int index
                                    required property string modelData
                                    property string option: ["notify","ask","quarantine"][index]
                                    label:modelData
                                    primary: option===(s.reaction||"notify")
                                    onTapped: {
                                        if(index===2)
                                            confirm("reaction",option,"Автоматически перемещать находки ClamAV из папок мониторинга в карантин? Возможны ложные срабатывания.");
                                        else
                                            run("reaction",option);
                                    }
                                }
                            }
                        }
                        Txt {
                            color:muted
                            font.pixelSize:12
                            text: "Автоизоляция действует только при фоновой проверке папок"
                        }
                    }
                }
                Title {
                    visible: page === 4
                    text: "Проверки и исключения"
                }
                Line {
                    visible: page === 4
                    heading: "Умная проверка"
                    detail: "Пропускать неизменённые файлы при фоновой и быстрой проверке"
                    button: s.smart ? "Выключить" : "Включить"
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
                                text: "Исключения"
                                font.weight: 600
                            }
                            Txt {
                                text: "Не влияет на системную защиту и перепроверку карантина"
                                color: muted
                                font.pixelSize: 12
                            }
                        }
                        Btn {
                            label: "+ Файл"
                            onTapped: excludeFile.open()
                        }
                        Btn {
                            label: "+ Папка"
                            onTapped: excludeFolder.open()
                        }
                    }
                }
                Repeater {
                    model: page === 4 ? (s.exclude || []) : []
                    delegate: Line {
                        required property string modelData
                        heading: "Исключено из проверки"
                        detail: modelData
                        button: "Убрать"
                        onTapped: run("remove", modelData)
                    }
                }
                Title {
                    visible: page === 4
                    text: "Фоновая работа"
                }
                Line {
                    visible: page === 4
                    heading: "Автоматическая пауза в играх"
                    detail: s.detected ? "Игра обнаружена. Проверки приостановлены." : s.gameInstalled ? "Распознавать игры Steam и GameMode" : "Распознавать запуски Steam. Дополнительно поддерживается GameMode."
                    button: s.game_auto ? "Выключить" : "Включить"
                    onTapped: run("game_auto", s.game_auto ? "off" : "on")
                }
                Line {
                    visible: page === 4
                    heading: "Сворачивать в системный трей"
                    detail: s.trayAvailable ? "Закрытие окна оставит значок в трее" : "Трей недоступен. Закрытие окна завершит интерфейс."
                    button: s.tray ? "Выключить" : "Включить"
                    onTapped: run("tray", s.tray ? "off" : "on")
                }
                Title {
                    visible: page === 4
                    text: "Фоновая проверка"
                }
                Line {
                    visible: page === 4
                    heading: s.monitor ? s.failedFolders ? "Недоступно папок: "+s.failedFolders : "Мониторинг включён" : "Мониторинг выключен"
                    detail: "После записи или перемещения файла · без блокировки открытия"
                    button: s.monitor ? "Отключить" : "Включить"
                    onTapped: {
                        if (s.monitor)
                            confirm("guard", "off", "Выключить мониторинг и очистить очередь? Сами файлы останутся на месте.");
                        else
                            run("guard", "on");
                    }
                }
                Line {
                    visible: page === 4
                    heading: "Папки для проверки"
                    detail: "При добавлении папки уже существующие файлы не проверяются"
                    button: "Добавить"
                    onTapped: watchFolder.open()
                }
                Repeater {
                    model: page === 4 ? (s.folders || []) : []
                    delegate: Line {
                        required property string modelData
                        heading: modelData
                        detail: s.recursive ? "Включая подпапки" : "Только эта папка"
                        button: (s.folders || []).length > 1 ? "Убрать" : ""
                        onTapped: run("folder_remove",modelData)
                    }
                }
                Line {
                    visible: page === 4
                    heading: "Вложенные папки"
                    detail: "Для всех папок мониторинга · без перехода по ссылкам"
                    button: s.recursive ? "Отключить" : "Включить"
                    onTapped: run("recursive",s.recursive ? "off" : "on")
                }
                Title {
                    visible: page === 4
                    text: "Системная защита при открытии"
                }
                Line {
                    visible: page === 4
                    heading: s.onAccess ? "Службы ClamAV запущены" : "Системная защита не активна"
                    detail: "Отдельные службы · постоянно в памяти · без игровой паузы"
                    enabled: !s.work
                    button: s.work ? "Подождите…" : s.onAccess ? "Отключить" : "Включить"
                    onTapped: confirm("polkit",s.onAccess ? "off":"on",s.onAccess ? "Остановить системную защиту Veyera и отключить её автозапуск?" : "Настроить системные службы через Polkit? Будут записаны конфигурация Veyera и две службы с автозапуском. Может потребоваться несколько подтверждений. Включая подпапки до 512 МиБ на файл.\n"+(s.folders||[]).join("\n"))
                }
                Line {
                    visible: page===4
                    heading: "Ручная настройка"
                    detail: "Скопировать команду для проверки в терминале"
                    button: "Скопировать"
                    onTapped: confirm("access",s.onAccess ? "off" : "on",s.onAccess ? "Скопировать команду остановки системной защиты Veyera?" : "Скопировать команду для терминала? Нужны права администратора. ClamAV будет блокировать обнаруженные угрозы при открытии файлов до 512 МиБ. Список папок фиксируется при настройке и включает подпапки.\n"+(s.folders || []).join("\n"))
                }
                Title {
                    visible: page === 4
                    text: "Производительность"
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
                            text: "Лимит одного ядра CPU. В игровом режиме сканирование приостанавливается."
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
                                    label: modelData ? modelData + " ГиБ" : "Без лимита"
                                    primary: s.ram === modelData
                                    enabled: !s.busy
                                    onTapped: run("ram", String(modelData))
                                }
                            }
                        }
                        Txt {
                            font.pixelSize: 12
                            color: muted
                            text: s.busy ? "Лимит памяти можно менять после проверки." : "Лимит памяти сканера. При превышении система может прервать проверку."
                        }
                    }
                }
                Title {
                    visible: page === 4
                    text: "Антивирусные базы"
                }
                Line {
                    visible: page === 4
                    heading: s.auto ? "FreshClam работает" : "Служба FreshClam не запущена"
                    detail: "Дата базы: " + s.db
                    button: s.auto ? "Проверить статус" : "Копировать команду"
                    onTapped: run(s.auto ? "refresh" : "copy")
                }
                Title {
                    visible: page === 4
                    text: "Расписание"
                }
                Line {
                    visible: page === 4
                    heading: "Быстрая проверка по дням недели"
                    detail: s.hour < 0 ? "Расписание выключено" : (s.days||[]).map(d=>["Пн","Вт","Ср","Чт","Пт","Сб","Вс"][d]).join(" ")+" · "+s.hour+":"+String(s.minute||0).padStart(2,"0")
                    button: s.hour < 0 ? "Включить" : "Отключить"
                    onTapped: run("schedule", s.hour < 0 ? timerSpec : "-1|0|")
                }
                Row {
                    visible: page===4
                    spacing: 6
                    Repeater {
                        model: ["Пн","Вт","Ср","Чт","Пт","Сб","Вс"]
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
                        text: "Час"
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
                    Txt { text: "Мин" }
                    Btn { label:"−"; onTapped:minutes.value=(minutes.value+59)%60 }
                    Txt { id:minutes; property int value:s.minute||0; text:String(value).padStart(2,"0") }
                    Btn { label:"+"; onTapped:minutes.value=(minutes.value+1)%60 }
                    Btn {
                        label: s.hour >= 0 ? "Применить" : "Включить"
                        onTapped: run("schedule", timerSpec)
                    }
                }
                Line {
                    visible: page === 4
                    heading: "Низкий приоритет"
                    detail: "Сканер выгружается после проверки. На паузе базы остаются в памяти."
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
                toast.show("Выберите один объект");
        }
    }
    Rectangle {
        id: toast
        visible: false
        radius: 12
        color: "#493039"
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
