import QtQuick 2.0
import SddmComponents 2.0

Rectangle {
    id: root
    width: 1280
    height: 800
    color: "#0f141e"

    property string currentUser: userModel.lastUser
    property int avatarStage: 0
    property string avatarUrl: root.avatarStage === 0 ? ("file:///var/lib/AccountsService/icons/" + root.currentUser) : ("file:///usr/share/sddm/faces/" + root.currentUser + ".face.icon")
    property string statusMessage: ""

    Image {
        id: avatarImg
        visible: false
        source: root.avatarUrl
        onStatusChanged: {
            if (status === Image.Ready) {
                meridianAvatarCanvas.requestPaint();
                lunaAvatarCanvas.requestPaint();
            } else if (status === Image.Error && root.avatarStage === 0) {
                root.avatarStage = 1;
            }
        }
    }
    property bool loggingIn: false
    property string clockText: Qt.formatDateTime(new Date(), "ddd d. MMM  HH:mm")

    property string activeSessionName: sessionBox.currentText ? sessionBox.currentText.toLowerCase() : ""
    property bool isXpLuna: activeSessionName.indexOf("luna") !== -1
    property bool isMeridian: !isXpLuna && (activeSessionName.indexOf("meridian") !== -1 || activeSessionName.indexOf("native") !== -1)

    Timer {
        interval: 15000
        running: true
        repeat: true
        onTriggered: root.clockText = Qt.formatDateTime(new Date(), "ddd d. MMM  HH:mm")
    }

    // 1. Neutral RiceBowl background
    Rectangle {
        anchors.fill: parent
        opacity: (!root.isMeridian && !root.isXpLuna) ? 1.0 : 0.0
        Behavior on opacity { NumberAnimation { duration: 220 } }
        gradient: Gradient {
            GradientStop { position: 0.0; color: "#0f141e" }
            GradientStop { position: 0.55; color: "#161e2e" }
            GradientStop { position: 1.0; color: "#0c1018" }
        }
    }

    // 2. Meridian Big-Sur-style background
    Item {
        anchors.fill: parent
        opacity: root.isMeridian ? 1.0 : 0.0
        Behavior on opacity { NumberAnimation { duration: 220 } }
        Image {
            anchors.fill: parent
            source: config.background ? config.background : "background.jpg"
            fillMode: Image.PreserveAspectCrop
        }
        Rectangle {
            anchors.fill: parent
            color: "#440d121c"
        }
    }

    // 3. XP Luna Welcome background
    Item {
        anchors.fill: parent
        opacity: root.isXpLuna ? 1.0 : 0.0
        Behavior on opacity { NumberAnimation { duration: 220 } }

        // Center cornflower blue gradient
        Rectangle {
            anchors.fill: parent
            gradient: Gradient {
                GradientStop { position: 0.0; color: "#5a7edc" }
                GradientStop { position: 0.5; color: "#4e72d1" }
                GradientStop { position: 1.0; color: "#3c64c8" }
            }
        }
        // Top navy bar
        Rectangle {
            anchors.top: parent.top
            anchors.left: parent.left
            anchors.right: parent.right
            height: 74
            color: "#00309c"
            Rectangle {
                anchors.bottom: parent.bottom
                anchors.left: parent.left
                anchors.right: parent.right
                height: 2
                color: "#7ca4f8"
            }
        }
        // Soft vertical divider
        Rectangle {
            anchors.centerIn: parent
            width: 1
            height: 260
            color: "#44ffffff"
        }
        // Bottom navy bar + orange hairline
        Rectangle {
            anchors.bottom: parent.bottom
            anchors.left: parent.left
            anchors.right: parent.right
            height: 68
            color: "#00309c"
            Rectangle {
                anchors.top: parent.top
                anchors.left: parent.left
                anchors.right: parent.right
                height: 2
                color: "#f7941d"
            }
        }
    }

    // Top-left real SDDM session selector
    ComboBox {
        id: sessionBox
        anchors.top: parent.top
        anchors.left: parent.left
        anchors.topMargin: 18
        anchors.leftMargin: 18
        width: 260
        height: 30
        model: sessionModel
        index: sessionModel.lastIndex >= 0 ? sessionModel.lastIndex : 0
        color: root.isXpLuna ? "#0046c7" : "#55161b24"
        borderColor: root.isXpLuna ? "#66ffffff" : "#33ffffff"
        focusColor: "#88ffffff"
        hoverColor: root.isXpLuna ? "#0058e6" : "#44283448"
        textColor: "#ffffff"
        menuColor: root.isXpLuna ? "#0038a8" : "#1b212c"
        font.family: config.font ? config.font : "Inter"
        font.pixelSize: 12
    }

    // Top-center subtle RiceBowl brand label (neutral mode)
    Text {
        anchors.top: parent.top
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.topMargin: 22
        visible: !root.isMeridian && !root.isXpLuna
        text: "RiceBowl"
        color: "#88eef2f7"
        font.family: config.font ? config.font : "Inter"
        font.pixelSize: 13
        font.weight: Font.Medium
    }

    // Top-right minimal clock pill
    Rectangle {
        anchors.top: parent.top
        anchors.right: parent.right
        anchors.topMargin: 18
        anchors.rightMargin: 18
        width: clockLabel.implicitWidth + 24
        height: 28
        radius: root.isXpLuna ? 6 : 14
        color: root.isXpLuna ? "#33001b5c" : "#55161b24"
        border.width: 1
        border.color: "#33ffffff"

        Text {
            id: clockLabel
            anchors.centerIn: parent
            text: root.clockText
            color: "#eef2f7"
            font.family: config.font ? config.font : "Inter"
            font.pixelSize: 12
            font.weight: Font.Medium
        }
    }

    // === MERIDIAN / NEUTRAL CENTER LOGIN CARD ===
    Column {
        anchors.centerIn: parent
        anchors.verticalCenterOffset: -18
        spacing: 14
        width: 300
        visible: !root.isXpLuna

        Rectangle {
            anchors.horizontalCenter: parent.horizontalCenter
            width: 96
            height: 96
            radius: 48
            color: "#66232b38"
            border.width: 2
            border.color: "#55ffffff"

            Canvas {
                id: meridianAvatarCanvas
                anchors.fill: parent
                visible: avatarImg.status === Image.Ready
                onPaint: {
                    var ctx = getContext("2d");
                    ctx.clearRect(0, 0, width, height);
                    if (avatarImg.status === Image.Ready) {
                        ctx.save();
                        ctx.beginPath();
                        ctx.arc(width / 2, height / 2, (width / 2) - 2, 0, Math.PI * 2);
                        ctx.clip();
                        ctx.drawImage(avatarImg, 2, 2, width - 4, height - 4);
                        ctx.restore();
                    }
                }
            }

            Text {
                anchors.centerIn: parent
                visible: avatarImg.status !== Image.Ready
                text: root.currentUser.length > 0 ? root.currentUser.charAt(0).toUpperCase() : "S"
                color: "#ffffff"
                font.family: config.font ? config.font : "Inter"
                font.pixelSize: 38
                font.weight: Font.DemiBold
            }
        }

        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            text: root.currentUser
            color: "#ffffff"
            font.family: config.font ? config.font : "Inter"
            font.pixelSize: 20
            font.weight: Font.DemiBold
        }

        Rectangle {
            anchors.horizontalCenter: parent.horizontalCenter
            width: 268
            height: 40
            radius: 20
            color: passwordInput.activeFocus ? "#70242c3a" : "#551c222d"
            border.width: 1
            border.color: passwordInput.activeFocus ? "#88ffffff" : "#44ffffff"

            Text {
                anchors.left: parent.left
                anchors.leftMargin: 16
                anchors.verticalCenter: parent.verticalCenter
                text: "Passwort eingeben"
                color: "#88eef2f7"
                font.family: config.font ? config.font : "Inter"
                font.pixelSize: 13
                visible: passwordInput.text.length === 0
            }

            TextInput {
                id: passwordInput
                anchors.left: parent.left
                anchors.right: submitBtn.left
                anchors.leftMargin: 16
                anchors.rightMargin: 8
                anchors.verticalCenter: parent.verticalCenter
                color: "#ffffff"
                font.family: config.font ? config.font : "Inter"
                font.pixelSize: 13
                echoMode: TextInput.Password
                focus: !root.isXpLuna
                enabled: !root.loggingIn

                Keys.onReturnPressed: root.doLogin(passwordInput.text)
                Keys.onEnterPressed: root.doLogin(passwordInput.text)
            }

            Rectangle {
                id: submitBtn
                anchors.right: parent.right
                anchors.rightMargin: 5
                anchors.verticalCenter: parent.verticalCenter
                width: 30
                height: 30
                radius: 15
                color: submitMouse.containsMouse ? "#55ffffff" : "#33ffffff"

                Text {
                    anchors.centerIn: parent
                    text: "→"
                    color: "#ffffff"
                    font.pixelSize: 14
                    font.weight: Font.Bold
                }

                MouseArea {
                    id: submitMouse
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: root.doLogin(passwordInput.text)
                }
            }
        }

        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            width: 290
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.WordWrap
            text: root.statusMessage.length > 0 ? root.statusMessage : "Passwort + Enter  ·  oder Enter für Fingerabdruck"
            color: root.statusMessage.length > 0 ? "#ffd166" : "#b8c4d4"
            font.family: config.font ? config.font : "Inter"
            font.pixelSize: 11
        }
    }

    // === XP LUNA SPLIT WELCOME CARD ===
    Row {
        anchors.centerIn: parent
        spacing: 64
        visible: root.isXpLuna

        // Left: original 4-tile geometric RiceBowl mark + prompt
        Column {
            anchors.verticalCenter: parent.verticalCenter
            spacing: 10
            width: 230

            Grid {
                columns: 2
                spacing: 4
                anchors.right: parent.right
                Rectangle { width: 18; height: 18; radius: 3; color: "#d9483b" }
                Rectangle { width: 18; height: 18; radius: 3; color: "#49a845" }
                Rectangle { width: 18; height: 18; radius: 3; color: "#2f7ae5" }
                Rectangle { width: 18; height: 18; radius: 3; color: "#f0b429" }
            }

            Text {
                anchors.right: parent.right
                text: "RiceBowl XP Luna"
                color: "#ffffff"
                font.family: config.font ? config.font : "Inter"
                font.pixelSize: 22
                font.weight: Font.Bold
            }

            Text {
                anchors.right: parent.right
                width: 220
                horizontalAlignment: Text.AlignRight
                wrapMode: Text.WordWrap
                text: "Passwort eingeben + Enter\noder Enter für Fingerabdruck"
                color: "#dce8ff"
                font.family: config.font ? config.font : "Inter"
                font.pixelSize: 12
            }
        }

        // Right: user tile + white password box + green Go button
        Column {
            anchors.verticalCenter: parent.verticalCenter
            spacing: 10
            width: 270

            Row {
                spacing: 14
                Rectangle {
                    width: 60
                    height: 60
                    radius: 8
                    color: "#2952b8"
                    border.width: 2
                    border.color: "#ffffff"
                    Canvas {
                        id: lunaAvatarCanvas
                        anchors.fill: parent
                        visible: avatarImg.status === Image.Ready
                        onPaint: {
                            var ctx = getContext("2d");
                            ctx.clearRect(0, 0, width, height);
                            if (avatarImg.status === Image.Ready) {
                                ctx.save();
                                ctx.beginPath();
                                ctx.roundedRect(2, 2, width - 4, height - 4, 6, 6);
                                ctx.clip();
                                ctx.drawImage(avatarImg, 2, 2, width - 4, height - 4);
                                ctx.restore();
                            }
                        }
                    }
                    Text {
                        anchors.centerIn: parent
                        visible: avatarImg.status !== Image.Ready
                        text: root.currentUser.length > 0 ? root.currentUser.charAt(0).toUpperCase() : "S"
                        color: "#ffffff"
                        font.family: config.font ? config.font : "Inter"
                        font.pixelSize: 26
                        font.weight: Font.Bold
                    }
                }
                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    text: root.currentUser
                    color: "#ffffff"
                    font.family: config.font ? config.font : "Inter"
                    font.pixelSize: 20
                    font.weight: Font.DemiBold
                }
            }

            Row {
                spacing: 8
                Rectangle {
                    width: 210
                    height: 34
                    radius: 5
                    color: "#ffffff"
                    border.width: 2
                    border.color: lunaPwInput.activeFocus ? "#f7941d" : "#7fa4e8"

                    TextInput {
                        id: lunaPwInput
                        anchors.fill: parent
                        anchors.leftMargin: 10
                        anchors.rightMargin: 10
                        verticalAlignment: TextInput.AlignVCenter
                        color: "#111111"
                        font.family: config.font ? config.font : "Inter"
                        font.pixelSize: 13
                        echoMode: TextInput.Password
                        focus: root.isXpLuna
                        enabled: !root.loggingIn

                        Keys.onReturnPressed: root.doLogin(lunaPwInput.text)
                        Keys.onEnterPressed: root.doLogin(lunaPwInput.text)
                    }
                }

                Rectangle {
                    width: 34
                    height: 34
                    radius: 5
                    color: lunaGoMouse.containsMouse ? "#45c93c" : "#3ab532"
                    border.width: 1
                    border.color: "#ffffff"

                    Text {
                        anchors.centerIn: parent
                        text: "→"
                        color: "#ffffff"
                        font.pixelSize: 16
                        font.weight: Font.Bold
                    }

                    MouseArea {
                        id: lunaGoMouse
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: root.doLogin(lunaPwInput.text)
                    }
                }
            }

            Text {
                width: 260
                wrapMode: Text.WordWrap
                text: root.statusMessage
                visible: root.statusMessage.length > 0
                color: "#ffe082"
                font.family: config.font ? config.font : "Inter"
                font.pixelSize: 11
            }
        }
    }

    // Bottom-center power dock
    Rectangle {
        anchors.bottom: parent.bottom
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottomMargin: root.isXpLuna ? 16 : 28
        height: 36
        radius: root.isXpLuna ? 6 : 18
        width: bottomRow.implicitWidth + 24
        color: root.isXpLuna ? "#33001b5c" : "#55161b24"
        border.width: 1
        border.color: "#33ffffff"

        Row {
            id: bottomRow
            anchors.centerIn: parent
            spacing: 10

            Rectangle {
                visible: sddm.canSuspend
                height: 28
                width: sleepLabel.implicitWidth + 14
                radius: 14
                color: sleepMouse.containsMouse ? "#33ffffff" : "transparent"
                Text {
                    id: sleepLabel
                    anchors.centerIn: parent
                    text: "Ruhezustand"
                    color: "#eef2f7"
                    font.family: config.font ? config.font : "Inter"
                    font.pixelSize: 12
                }
                MouseArea {
                    id: sleepMouse
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: sddm.suspend()
                }
            }

            Rectangle {
                visible: sddm.canReboot
                height: 28
                width: rebootLabel.implicitWidth + 14
                radius: 14
                color: rebootMouse.containsMouse ? "#33ffffff" : "transparent"
                Text {
                    id: rebootLabel
                    anchors.centerIn: parent
                    text: "Neustart"
                    color: "#eef2f7"
                    font.family: config.font ? config.font : "Inter"
                    font.pixelSize: 12
                }
                MouseArea {
                    id: rebootMouse
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: sddm.reboot()
                }
            }

            Rectangle {
                visible: sddm.canPowerOff
                height: 28
                width: powerLabel.implicitWidth + 14
                radius: 14
                color: powerMouse.containsMouse ? "#33ffffff" : "transparent"
                Text {
                    id: powerLabel
                    anchors.centerIn: parent
                    text: "Ausschalten"
                    color: "#eef2f7"
                    font.family: config.font ? config.font : "Inter"
                    font.pixelSize: 12
                }
                MouseArea {
                    id: powerMouse
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: sddm.powerOff()
                }
            }
        }
    }

    function doLogin(pwText) {
        if (root.loggingIn) return;
        root.loggingIn = true;
        root.statusMessage = "";
        sddm.login(root.currentUser, pwText, sessionBox.index);
    }

    Connections {
        target: sddm
        onLoginFailed: {
            root.loggingIn = false;
            passwordInput.text = "";
            lunaPwInput.text = "";
            root.statusMessage = "Anmeldung fehlgeschlagen – bitte erneut versuchen";
            if (root.isXpLuna) lunaPwInput.forceActiveFocus();
            else passwordInput.forceActiveFocus();
        }
        onLoginSucceeded: {
            root.statusMessage = "";
        }
        onInformationMessage: {
            root.statusMessage = message;
        }
    }
}
