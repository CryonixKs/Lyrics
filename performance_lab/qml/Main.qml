import QtQuick
import QtQuick.Controls

Window {
    id: root
    width: 960
    height: 600
    visible: true
    color: "#0b0b13"
    title: "Lyrics Rendering Lab — QML"

    property string trackTitle: "No Scrubs"
    property string trackArtist: "TLC"
    property real position: 42
    property real duration: 214

    Rectangle {
        anchors.fill: parent
        gradient: Gradient {
            GradientStop { position: 0.0; color: "#171326" }
            GradientStop { position: 0.55; color: "#0d0d16" }
            GradientStop { position: 1.0; color: "#090a11" }
        }
    }

    Rectangle {
        id: ambient
        width: 420; height: 420; radius: 210
        x: 520; y: -170
        color: "#8054c8"
        opacity: 0.12
        SequentialAnimation on opacity {
            loops: Animation.Infinite
            NumberAnimation { to: 0.20; duration: 2600; easing.type: Easing.InOutSine }
            NumberAnimation { to: 0.08; duration: 2600; easing.type: Easing.InOutSine }
        }
    }

    Column {
        anchors.fill: parent
        anchors.margins: 42
        spacing: 0

        Row {
            spacing: 20
            Rectangle {
                width: 92; height: 92; radius: 16
                gradient: Gradient {
                    GradientStop { position: 0; color: "#d78acb" }
                    GradientStop { position: 1; color: "#544080" }
                }
                Text { anchors.centerIn: parent; text: "TLC"; color: "white"; font.pixelSize: 24; font.bold: true }
            }
            Column {
                anchors.verticalCenter: parent.verticalCenter
                spacing: 7
                Text { text: root.trackTitle; color: "#ffffff"; font.pixelSize: 27; font.bold: true }
                Text { text: root.trackArtist + "  ·  FanMail"; color: "#bcb6ca"; font.pixelSize: 15 }
            }
            Item { width: 1; height: 1 }
        }

        Item { height: 34; width: 1 }

        Column {
            width: parent.width
            spacing: 14
            Text { text: "I don't want no scrub"; color: "#ffffff"; font.pixelSize: 28; font.bold: true; opacity: 1.0 }
            Text { text: "A scrub is a guy that can't get no love from me"; color: "#c8c1d3"; font.pixelSize: 20; wrapMode: Text.WordWrap; width: 780 }
            Text { text: "Hanging out the passenger side"; color: "#91899f"; font.pixelSize: 20; opacity: 0.78 }
            Text { text: "Of his best friend's ride"; color: "#777083"; font.pixelSize: 20; opacity: 0.55 }
        }

        Item { height: 1; Layout.fillHeight: true; width: 1 }

        Rectangle {
            width: parent.width; height: 4; radius: 2
            color: "#393344"
            Rectangle {
                width: parent.width * Math.max(0, Math.min(1, root.position / root.duration))
                height: parent.height; radius: 2; color: "#d68bd2"
            }
        }
        Row {
            width: parent.width
            Text { text: Math.floor(root.position/60) + ":" + ("0"+Math.floor(root.position%60)).slice(-2); color: "#aaa3b7"; font.pixelSize: 12 }
            Item { width: parent.width - 90; height: 1 }
            Text { text: "3:34"; color: "#aaa3b7"; font.pixelSize: 12 }
        }
        Item { height: 18; width: 1 }
        Row {
            anchors.horizontalCenter: parent.horizontalCenter
            spacing: 30
            Text { text: "‹"; color: "#ddd5e8"; font.pixelSize: 32 }
            Rectangle {
                width: 52; height: 52; radius: 26; color: "#eee5f5"
                Text { anchors.centerIn: parent; text: "Ⅱ"; color: "#171321"; font.pixelSize: 22 }
            }
            Text { text: "›"; color: "#ddd5e8"; font.pixelSize: 32 }
        }
    }
}
