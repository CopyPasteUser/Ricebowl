import QtQuick 2.0
import SddmComponents 2.0

Rectangle {
    id: root
    width: 1280
    height: 800
    color: "#0d121c"

    property string currentUser: userModel.lastUser
    property int sessionIndex: sessionModel.lastIndex >= 0 ? sessionModel.lastIndex : 0
    property string statusMessage: ""
    property bool loggingIn: false
    property string clockText: Qt.formatDateTime(new Date(), "ddd d. MMM  HH:mm")

    Timer {
        interval: 15000
        running: true
        repeat: true
        onTriggered: root.clockText = Qt.formatDateTime(new Date(), "ddd d. MMM  HH:mm")
    }

    Image {
        anchors.fill: parent
        source: config.background ? config.background : "background.jpg"
        fillMode: Image.PreserveAspectCrop
    }

    Rectangle {
        anchors.fill: parent
        color: "#440d121c"
    }

    // Top-right minimal clock pill
    Rectangle {
        anchors.top: parent.top
        anchors.right: parent.right
        anchors.topMargin: 14
        anchors.rightMargin: 18
        width: clockLabel.implicitWidth + 24
        height: 26
        radius: 13
        color: "#55161b24"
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

    // Hidden ComboBox to resolve session name cleanly across Qt5/SDDM versions
    ComboBox {
        id: sessionHelper
        visible: false
        model: sessionModel
        index: root.sessionIndex
    }

    // Center login card
    Column {
        anchors.centerIn: parent
        anchors.verticalCenterOffset: -20
        spacing: 14
        width: 300

        // Avatar circle
        Rectangle {
            anchors.horizontalCenter: parent.horizontalCenter
            width: 96
            height: 96
            radius: 48
            color: "#66232b38"
            border.width: 2
            border.color: "#55ffffff"

            Text {
                anchors.centerIn: parent
                text: root.currentUser.length > 0 ? root.currentUser.charAt(0).toUpperCase() : "S"
                color: "#ffffff"
                font.family: config.font ? config.font : "Inter"
                font.pixelSize: 38
                font.weight: Font.DemiBold
            }
        }

        // User name
        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            text: root.currentUser
            color: "#ffffff"
            font.family: config.font ? config.font : "Inter"
            font.pixelSize: 20
            font.weight: Font.DemiBold
        }

        // Frosted pill password box
        Rectangle {
            id: passwordPill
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
                focus: true
                enabled: !root.loggingIn

                Keys.onReturnPressed: root.doLogin()
                Keys.onEnterPressed: root.doLogin()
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
                    onClicked: root.doLogin()
                }
            }
        }

        // Hint / PAM status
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

    // Bottom-center frosted pill dock (Session + Power)
    Rectangle {
        anchors.bottom: parent.bottom
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottomMargin: 28
        height: 38
        radius: 19
        width: bottomRow.implicitWidth + 24
        color: "#55161b24"
        border.width: 1
        border.color: "#33ffffff"

        Row {
            id: bottomRow
            anchors.centerIn: parent
            spacing: 10

            // Session switcher
            Rectangle {
                height: 28
                width: sessionText.implicitWidth + 18
                radius: 14
                color: sessionMouse.containsMouse ? "#33ffffff" : "transparent"

                Text {
                    id: sessionText
                    anchors.centerIn: parent
                    text: sessionHelper.currentText ? sessionHelper.currentText : "Session"
                    color: "#eef2f7"
                    font.family: config.font ? config.font : "Inter"
                    font.pixelSize: 12
                }

                MouseArea {
                    id: sessionMouse
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: {
                        var count = sessionModel.rowCount();
                        if (count > 0) {
                            root.sessionIndex = (root.sessionIndex + 1) % count;
                        }
                    }
                }
            }

            Rectangle { width: 1; height: 16; anchors.verticalCenter: parent.verticalCenter; color: "#33ffffff" }

            // Sleep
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

            // Restart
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

            // Power off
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

    function doLogin() {
        if (root.loggingIn) return;
        root.loggingIn = true;
        root.statusMessage = "";
        sddm.login(root.currentUser, passwordInput.text, root.sessionIndex);
    }

    Connections {
        target: sddm
        onLoginFailed: {
            root.loggingIn = false;
            passwordInput.text = "";
            root.statusMessage = "Anmeldung fehlgeschlagen – bitte erneut versuchen";
            passwordInput.forceActiveFocus();
        }
        onLoginSucceeded: {
            root.statusMessage = "";
        }
        onInformationMessage: {
            root.statusMessage = message;
        }
    }
}
