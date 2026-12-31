"""macOS 에서만 다르게 적는 문구. 여기 없는 것은 언어마다 있는 표를 그대로 쓴다."""
from __future__ import annotations

STRINGS: dict[str, dict[str, str]] = {
    "ko": {
        "link.placeholder_target": "예: smb://PC이름/공유폴더/보고서.xlsx",
        "settings.check_autostart": "로그인할 때 자동 실행",
        "settings.check_tray": "메뉴 막대 아이콘 표시",
        "settings.check_close_to_tray": "창을 닫아도 계속 실행",
        "settings.image_viewer_system": "macOS 기본 뷰어",
        "settings.note_backup_same_disk":
            "메모와 같은 디스크입니다. 다른 디스크나 공유 폴더를 권장합니다.",
        "main.tray_running_hint": "메뉴 막대에서 계속 실행됩니다.",
    },
    "en": {
        "link.placeholder_target": "e.g. smb://PC-name/Shared/report.xlsx",
        "settings.check_autostart": "Run automatically at login",
        "settings.check_tray": "Show menu bar icon",
        "settings.check_close_to_tray": "Keep running when the window is closed",
        "settings.image_viewer_system": "macOS default viewer",
        "settings.note_backup_same_disk":
            "Same disk as the notes. Another disk or a shared folder is safer.",
        "main.tray_running_hint": "Still running in the menu bar.",
    },
    "ja": {
        "link.placeholder_target": "例: smb://PC名/共有フォルダー/報告書.xlsx",
        "settings.check_autostart": "ログイン時に自動実行",
        "settings.check_tray": "メニューバーにアイコンを表示",
        "settings.check_close_to_tray": "ウィンドウを閉じても終了しない",
        "settings.image_viewer_system": "macOS 既定のビューアー",
        "settings.note_backup_same_disk":
            "メモと同じディスクです。別のディスクか共有フォルダーをおすすめします。",
        "main.tray_running_hint": "メニューバーで実行中です。",
    },
    "zh-Hans": {
        "link.placeholder_target": "例如：smb://电脑名/共享/报告.xlsx",
        "settings.check_autostart": "登录时自动运行",
        "settings.check_tray": "显示菜单栏图标",
        "settings.check_close_to_tray": "关闭窗口后继续运行",
        "settings.image_viewer_system": "macOS 默认查看器",
        "settings.note_backup_same_disk": "与便签位于同一磁盘。改用其他磁盘或共享文件夹更安全。",
        "main.tray_running_hint": "仍在菜单栏中运行。",
    },
    "zh-Hant": {
        "link.placeholder_target": "例如：smb://電腦名稱/共用資料夾/報告.xlsx",
        "settings.check_autostart": "登入時自動執行",
        "settings.check_tray": "顯示選單列圖示",
        "settings.check_close_to_tray": "關閉視窗後仍繼續執行",
        "settings.image_viewer_system": "macOS 預設檢視器",
        "settings.note_backup_same_disk": "與便利貼位於同一個磁碟。存到其他磁碟或共用資料夾較安全。",
        "main.tray_running_hint": "仍在選單列中執行。",
    },
    "es": {
        "link.placeholder_target": "Ej.: smb://Equipo/Compartido/informe.xlsx",
        "settings.check_autostart": "Ejecutar al iniciar sesión",
        "settings.check_tray": "Mostrar icono en la barra de menús",
        "settings.check_close_to_tray": "Seguir en ejecución al cerrar la ventana",
        "settings.image_viewer_system": "Visor de macOS",
        "settings.note_backup_same_disk":
            "Mismo disco que las notas. Es más seguro usar otro disco o una carpeta compartida.",
        "main.tray_running_hint": "Sigue en ejecución en la barra de menús.",
    },
}
