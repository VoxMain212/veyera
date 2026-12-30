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
    title: "Veyra"
    color: "#101419"
    property var s: api.state
    property int page: 0
    property var titles: ["Обзор", "Проверка", "История", "Карантин", "Настройки"]
    property color mint: "#66e5c1"
    property color muted: "#97a7b9"
    property color card: "#1a2028"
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
            border.color: "#3b4855"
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
                color: summary.entry.hits?.length ? "#ffbb86" : mint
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
                        color: "#11171d"
                    }
                    padding: 14
                    text: "Область проверки\n" + (summary.entry.paths || []).join("\n") + "\n\nОбнаружения\n" + ((summary.entry.hits || []).map(h => h.signature + "  ·  " + h.path).join("\n") || "Нет записей") + "\n\nПредупреждения (до 30)\n" + ((summary.entry.warnings || []).join("\n") || "Нет записей")
                }
            }
            Btn {
                visible: (summary.entry.hits || []).length > 0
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
        color: "#eff4fa"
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
        color: primary ? (hover.hovered ? "#91f7d8" : mint) : (hover.hovered ? "#344252" : "#28333f")
        opacity: enabled ? 1 : .48
        Txt {
            id: caption
            anchors.centerIn: parent
            text: parent.label
            color: parent.primary ? "#0c302b" : "#edf4ff"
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
        Keys.onReturnPressed: tapped()
        Keys.onSpacePressed: tapped()
        border.color: activeFocus ? "white" : "transparent"
        Accessible.role: Accessible.Button
        Accessible.name: label
        Accessible.onPressAction: tapped()
    }
    component Panel: Rectangle {
        color: card
        radius: 16
        border.color: "#29333d"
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
        onAccepted: run("custom", selectedFile.toString())
    }
    FolderDialog {
        id: folder
        title: "Выберите папку"
        onAccepted: run("custom", selectedFolder.toString())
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
        color: "#151a21"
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
                text: "Veyra"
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
                    color: page === index ? "#203b38" : nav.hovered ? "#202832" : "transparent"
                    Row {
                        anchors.verticalCenter: parent.verticalCenter
                        x: 16
                        spacing: 13
                        Image {
                            width: 20
                            height: 20
                            source: "icons/" + ["home", "scan", "clock", "box", "settings"][index] + ".svg"
                        }
                        Txt {
                            text: modelData
                            color: page === index ? mint : "#b3bfce"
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
                    border.color: activeFocus ? mint : "transparent"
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
                text: "Veyra  0.2.0   /   Linux"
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
        anchors.margins: 32
        spacing: 21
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
                label: s.game ? "Игровой режим  ·  Вкл" : "Игровой режим"
                primary: s.game
                onTapped: run("game", s.game ? "off" : "on")
            }
            Rectangle {
                radius: 17
                color: s.valid ? "#18302d" : "#392e20"
                implicitWidth: dbLabel.width + 40
                implicitHeight: 32
                Rectangle {
                    x: 13
                    anchors.verticalCenter: parent.verticalCenter
                    width: 7
                    height: 7
                    radius: 4
                    color: s.valid ? mint : "#ffd08c"
                }
                Txt {
                    id: dbLabel
                    x: 27
                    anchors.verticalCenter: parent.verticalCenter
                    text: s.valid ? "Базы актуальны" : "Проверьте базы"
                    font.pixelSize: 12
                    color: s.valid ? mint : "#ffd08c"
                }
            }
        }
        Panel {
            visible: page <= 1
            Layout.preferredHeight: Math.min(230, win.height * .30)
            clip: true
            border.color: "#29423f"
            gradient: Gradient {
                orientation: Gradient.Horizontal
                GradientStop {
                    position: 0
                    color: "#19262b"
                }
                GradientStop {
                    position: 1
                    color: "#12322f"
                }
            }
            Image {
                source: "icons/radar.svg"
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                width: parent.width * .425
                height: width * 2 / 3
                sourceSize.width: 720
                sourceSize.height: 480
            }
            Column {
                anchors.verticalCenter: parent.verticalCenter
                x: 28
                spacing: 10
                width: parent.width * .61
                Txt {
                    text: s.game ? "ИГРОВОЙ РЕЖИМ" : s.busy ? "СКАНИРОВАНИЕ" : s.hits.length ? "ТРЕБУЕТСЯ ВНИМАНИЕ" : s.monitor ? "МОНИТОРИНГ ЗАГРУЗОК" : "ПРОВЕРКА ПО ЗАПРОСУ"
                    color: mint
                    font.pixelSize: 11
                    font.weight: 650
                    font.letterSpacing: 1.55
                }
                Txt {
                    text: s.game ? "Проверки на паузе" : !s.busy && s.hits.length ? "Обнаружено: " + s.hits.length : s.busy ? (s.legacy ? "Идёт проверка системы" : s.current.title || "Запуск проверки") : (s.valid ? "Готово к проверке" : "Проверьте настройки")
                    font.pixelSize: 25
                    font.weight: 650
                    width: parent.width
                }
                Txt {
                    text: s.game ? "Файлов в очереди: " + s.waiting + "  ·  Пауза до выключения режима" : s.busy ? (s.legacy ? "ClamView  ·  Работает в фоне" : "Проверено файлов: " + (s.current.count || 0) + "   •   Находок: " + (s.current.hits || []).length) : s.monitor ? "Downloads   ·   " + (profiles[s.profile] || "Стандарт") + "   ·   В очереди: " + s.waiting : "Обновление баз: " + s.db
                    color: "#b2c7ca"
                    width: parent.width
                    font.pixelSize: 13
                }
                Item {
                    width: 1
                    height: 1
                }
                Btn {
                    label: s.game ? "Возобновить проверки" : s.download ? "Настройки загрузок" : !s.busy && s.hits.length ? "Проверить находки" : s.busy ? (s.legacy ? "Открыть журнал" : "Остановить") : "Быстрая проверка"
                    primary: true
                    onTapped: {
                        if (s.game)
                            run("game", "off");
                        else if (s.download)
                            page = 4;
                        else if (!s.busy && s.hits.length)
                            page = 3;
                        else if (s.legacy)
                            run("legacy");
                        else if (s.busy)
                            confirm("stop", "", "Остановить текущую проверку?");
                        else
                            run("quick");
                    }
                }
            }
        }
        Title {
            visible: page <= 1
            text: page === 0 ? "Выберите проверку" : "Область проверки"
        }
        RowLayout {
            visible: page <= 1
            spacing: 12
            Layout.fillWidth: true
            Repeater {
                model: page === 0 ? [0, 1, 2] : [0, 1, 2, 3]
                delegate: Panel {
                    required property int modelData
                    Layout.preferredWidth: 1
                    implicitHeight: 132
                    color: over.hovered && !s.busy ? "#222d38" : card
                    border.color: activeFocus ? mint : "#29333d"
                    Image {
                        x: 18
                        y: 18
                        width: 26
                        height: 26
                        source: "icons/" + ["pc", "folder", "file", "bolt"][modelData] + ".svg"
                    }
                    Image {
                        anchors.right: parent.right
                        anchors.rightMargin: 15
                        y: 20
                        width: 18
                        height: 18
                        opacity: s.busy ? .2 : .8
                        source: "icons/arrow.svg"
                    }
                    Txt {
                        x: 18
                        y: 61
                        text: ["Вся система", "Папка", "Файл", "Быстрая"][modelData]
                        font.pixelSize: 16
                        font.weight: 600
                    }
                    Txt {
                        x: 18
                        y: 91
                        width: parent.width - 24
                        text: ["Доступные файлы", "С подпапками", "Один объект", "Загрузки и запуск"][modelData]
                        color: muted
                        font.pixelSize: 12
                    }
                    function select() {
                        if (!s.busy) {
                            if (modelData === 0)
                                run("full");
                            if (modelData === 1)
                                folder.open();
                            if (modelData === 2)
                                file.open();
                            if (modelData === 3)
                                run("quick");
                        } else
                            toast.show("Сначала дождитесь завершения проверки");
                    }
                    HoverHandler {
                        id: over
                        cursorShape: s.busy ? Qt.ForbiddenCursor : Qt.PointingHandCursor
                    }
                    TapHandler {
                        onTapped: parent.select()
                    }
                    activeFocusOnTab: true
                    Keys.onReturnPressed: select()
                }
            }
        }
        RowLayout {
            visible: page === 0 || page === 2
            Layout.fillWidth: true
            Title {
                text: page === 0 ? "Последняя проверка" : "Отчёты"
                Layout.fillWidth: true
            }
            Btn {
                label: page === 0 ? "Вся история" : "Папка отчётов"
                onTapped: page === 0 ? page = 2 : run("logs")
            }
        }
        Line {
            visible: page === 0
            property var last: (s.reports || [])[0]
            heading: last ? last.title : s.busy ? "Ожидаем результат" : "Проверок пока нет"
            detail: last ? last.date + "   ·   " + last.status : "Здесь появится сводка после завершения проверки"
            button: last ? "Отчёт" : ""
            onTapped: details(0)
        }
        Line {
            visible: page === 1
            heading: "Проверка без удаления"
            detail: "Перетащите файл или папку в окно. Для изоляции потребуется подтверждение."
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
                Repeater {
                    model: page === 2 ? s.reports : []
                    delegate: Line {
                        required property var modelData
                        required property int index
                        heading: modelData.title + "   ·   " + modelData.status
                        detail: modelData.date + "    /    Файлов: " + modelData.count + "    /    Предупреждений: " + modelData.errors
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
                    detail: "Здесь отображаются находки из отчётов Veyra"
                }
                Title {
                    visible: page === 3
                    text: "Изолированные файлы"
                }
                Repeater {
                    model: page === 3 ? s.vault : []
                    delegate: Line {
                        required property var modelData
                        heading: modelData.signature
                        detail: modelData.path
                        button: "Восстановить"
                        onTapped: confirm("restore", modelData.key, "Возможна угроза. Вернуть файл?\n" + modelData.path)
                    }
                }
                Line {
                    visible: page === 3 && !s.vault.length
                    heading: "Карантин пуст"
                    detail: "Veyra не перемещает файлы автоматически"
                }
                Title {
                    visible: page === 4
                    text: "Фоновая проверка"
                }
                Line {
                    visible: page === 4
                    heading: s.monitor ? "Downloads · мониторинг включён" : "Downloads · мониторинг выключен"
                    detail: "После сохранения, без подпапок и блокировки открытия"
                    button: s.monitor ? "Отключить" : "Включить"
                    onTapped: {
                        if (s.monitor)
                            confirm("guard", "off", "Выключить мониторинг и очистить очередь загрузок? Сами файлы останутся на месте.");
                        else
                            run("guard", "on");
                    }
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
                    heading: "Ежедневная быстрая проверка"
                    detail: s.hour < 0 ? "Расписание выключено" : "Ежедневно в " + s.hour + ":00 по местному времени"
                    button: s.hour < 0 ? "Включить" : "Отключить"
                    onTapped: run("schedule", s.hour < 0 ? String(hr.value) : "-1")
                }
                RowLayout {
                    visible: page === 4
                    spacing: 16
                    Txt {
                        text: "Час запуска"
                        color: muted
                    }
                    SpinBox {
                        id: hr
                        from: 0
                        to: 23
                        value: s.hour >= 0 ? s.hour : 12
                    }
                    Btn {
                        label: "Применить"
                        onTapped: run("schedule", String(hr.value))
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
            visible: page <= 1
        }
    }
    DropArea {
        anchors.fill: parent
        onDropped: drop => {
            if (drop.hasUrls && drop.urls.length === 1)
                run("custom", drop.urls[0].toString());
            else
                toast.show("Выберите один объект");
        }
    }
    Rectangle {
        id: toast
        visible: false
        radius: 12
        color: "#354352"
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
