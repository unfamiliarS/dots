import qs.services
import qs.modules.common
import qs.modules.common.widgets
import QtQuick
import QtQuick.Layouts
import Quickshell
import Quickshell.Hyprland

Item {
    id: root
    readonly property HyprlandMonitor monitor: Hyprland.monitorFor(root.QsWindow.window?.screen)
    readonly property int workspaceId: monitor?.activeWorkspace?.id ?? 0
    readonly property var workspace: HyprlandData.workspaceById[workspaceId]
    readonly property var lastWindow: HyprlandData.windowByAddress[workspace?.lastwindow]
    readonly property var displayedWindow: lastWindow?.workspace?.id === workspaceId
        ? lastWindow : HyprlandData.biggestWindowForWorkspace(workspaceId)

    implicitWidth: appName.implicitWidth

    StyledText {
        id: appName
        anchors.verticalCenter: parent.verticalCenter
        anchors.left: parent.left
        anchors.right: parent.right
        font.pixelSize: Appearance.font.pixelSize.small
        color: Appearance.colors.colOnLayer0
        elide: Text.ElideRight
        text: root.displayedWindow?.class || Translation.tr("Desktop")
    }
}
