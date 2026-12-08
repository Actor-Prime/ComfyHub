; ============================================================
; ComfyHub 安装程序（NSIS 3.11 + MUI2 + 暗色主题）
; 许可：本脚本原创，遵循项目 MIT 许可
; 编译：makensis ComfyHub.nsi
; ============================================================
Unicode true

!include "MUI2.nsh"
!include "FileFunc.nsh"
!include "WordFunc.nsh"
!include "LogicLib.nsh"
!insertmacro VersionCompare   ; 降级检测用（.onInit，宏在 WordFunc.nsh）

; ---------- 基本信息 ----------
!define APP_NAME       "ComfyHub"
!define APP_NAME_CN    "ComfyHub 多实例管理器"
!define APP_VERSION    "0.8.59"
!define APP_PUBLISHER  "LeiMengStudio"
!define APP_URL        "https://gitee.com/ActorPrime/ComfyHub"
!define APP_URL_GH     "https://github.com/Actor-Prime/ComfyHub"
!define APP_EXE        "ComfyHub.exe"
!define UNINST_KEY     "Software\Microsoft\Windows\CurrentVersion\Uninstall\ComfyHub"
!define SRC_DIR        "..\dist\ComfyHub"
!define OUT_FILE       "..\dist\ComfyHub_Setup_${APP_VERSION}.exe"

Name "${APP_NAME_CN}"
BrandingText "${APP_NAME_CN} v${APP_VERSION}"
OutFile "${OUT_FILE}"
InstallDir "$LOCALAPPDATA\Programs\${APP_NAME}"
InstallDirRegKey HKCU "Software\${APP_NAME}" "InstallDir"
RequestExecutionLevel user
SetCompressor /SOLID lzma
ShowInstDetails show
ShowUninstDetails show

; 静默更新时是否在装完后自动启动程序（由 /LAUNCH 置 1，见 .onInit / .onInstSuccess）
Var LAUNCH_AFTER

VIProductVersion "0.8.59.0"
VIAddVersionKey "ProductName"     "${APP_NAME_CN}"
VIAddVersionKey "FileDescription" "${APP_NAME_CN} 安装程序"
VIAddVersionKey "FileVersion"     "${APP_VERSION}"
VIAddVersionKey "ProductVersion"  "${APP_VERSION}"
VIAddVersionKey "CompanyName"     "${APP_PUBLISHER}"
VIAddVersionKey "LegalCopyright"  "MIT License"

; ---------- 界面：暗色主题 ----------
!define MUI_ABORTWARNING
!define MUI_ICON   "..\assets\icon.ico"
!define MUI_UNICON "..\assets\icon.ico"
!define MUI_HEADERIMAGE
!define MUI_HEADERIMAGE_BITMAP "..\assets\installer\header.bmp"
!define MUI_HEADERIMAGE_RIGHT
!define MUI_WELCOMEFINISHPAGE_BITMAP "..\assets\installer\welcome.bmp"
!define MUI_UNWELCOMEFINISHPAGE_BITMAP "..\assets\installer\welcome.bmp"
!define MUI_BGCOLOR "0F141B"
!define MUI_TEXTCOLOR "FFFFFF"
!define MUI_WELCOMEPAGE_TITLE "欢迎安装 ${APP_NAME_CN}"
!define MUI_WELCOMEPAGE_TEXT  "这个向导将引导你完成 ComfyHub 的安装。$\r$\n$\r$\nComfyHub 是 ComfyUI 多实例管理器：一键装环境、插件市场、启动模式、批量任务、任务通知。$\r$\n$\r$\n安装到当前用户目录，无需管理员权限。"

!define MUI_LICENSEPAGE_CHECKBOX            ; 用勾选框，必须打勾才能下一步
!define MUI_LICENSEPAGE_CHECKBOX_TEXT "我已阅读并同意以上条款，愿意承担相应使用责任"

!define MUI_FINISHPAGE_RUN "$INSTDIR\${APP_EXE}"
!define MUI_FINISHPAGE_RUN_TEXT "立即运行 ${APP_NAME}"
; 第二个勾选框：创建桌面快捷方式（默认勾选，由 Finish 页的 ShowReadme 回调执行）
!define MUI_FINISHPAGE_SHOWREADME ""
!define MUI_FINISHPAGE_SHOWREADME_TEXT "创建桌面快捷方式"
!define MUI_FINISHPAGE_SHOWREADME_FUNCTION CreateDesktopShortcut
!define MUI_FINISHPAGE_TEXT  "已经成功安装到本机。"
!insertmacro MUI_PAGE_WELCOME
; 用户同意书：必须勾选"我接受"才能继续
; ⚠ docs\DISCLAIMER_unicode.txt 是 docs\DISCLAIMER.txt 的 UTF-16 版本（NSIS 许可页中文须 UTF-16），
;   两份内容必须同步修改，否则安装向导许可页与 README 链接的声明不一致
!insertmacro MUI_PAGE_LICENSE "..\docs\DISCLAIMER_unicode.txt"
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH

!insertmacro MUI_UNPAGE_WELCOME
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_UNPAGE_FINISH

!insertmacro MUI_LANGUAGE "SimpChinese"
!insertmacro MUI_LANGUAGE "English"

; ---------- onInit：读回安装路径 + 处理运行中的实例 ----------
Var RunLabelChecked

; ---- silent install (/S): launch the new version after success ----
; Interactive install uses MUI_FINISHPAGE_RUN; silent mode has no finish page.
; ---------- 静默安装完成后的收尾启动 ----------
; NSIS 静默模式不显示任何页面，MUI_FINISHPAGE_RUN 永不执行 —— 自更新把程序关掉之后，
; 只有这里能把新版本拉回来（客户 2026-11-22 报「更新完不会自动打开」）。
; 2026-11-22 加 Sleep 600：安装器这时还在退出，立刻 Exec 有概率让新进程拿到
; 尚未完全释放的文件句柄 / 抢不到单实例锁，表现就是"程序闪一下就没了"。
Function .onInstSuccess
    ${If} ${Silent}
        Sleep 600
        Exec '"$INSTDIR\${APP_EXE}"'
    ${EndIf}
FunctionEnd

Function .onInit
    ; ★ 静默更新收尾启动开关（2026-11-22）：自更新链路先把它放进环境变量再启动安装器。
    ;   目前只用于日志/排查（真正启动由下方 .onInstSuccess 无条件负责），
    ;   避免以后又出现"到底谁该拉起程序"的扯皮。
    ;   用环境变量而不是命令行参数：ReadEnvStr 是内置命令，不依赖 FileFunc/WordFunc
    ;   里那些需要 !insertmacro 才能用的宏（本脚本只插了 VersionCompare）。
    ReadEnvStr $R2 "COMFYHUB_LAUNCH_AFTER"
    ${If} $R2 == "1"
        StrCpy $LAUNCH_AFTER "1"
    ${EndIf}

    ; ★ 安装器单实例互斥（2026-11-05 实测：双安装器并发时，A 的 rd 清空会把
    ;   B 正在解压的 _internal 拆掉，装出 67/224 文件的残废状态）
    System::Call 'kernel32::CreateMutexW(i 0, i 0, t "ComfyHub_Setup_Mutex") ?e'
    Pop $R0
    ${If} $R0 != 0            ; 0=成功持有；183=ERROR_ALREADY_EXISTS
        ${IfNot} ${Silent}    ; 静默模式直接退出（MessageBox 会卡住无人点的框）
            MessageBox MB_OK|MB_ICONEXCLAMATION \
                "检测到另一个 ComfyHub 安装程序正在运行，请等它结束再试。"
        ${EndIf}
        Abort
    ${EndIf}

    ; 记住上次安装位置（升级时回到原处）。
    ; 但命令行显式 /D= 指定的目录不能被它覆盖：/D 在 .onInit 之前就已写进 $INSTDIR，
    ; 原来无条件 StrCpy 会让「装到指定目录」静默失效（2026-11-22 实测踩到：
    ; 传了 /D=C:\ch_test_inst，实际还是装回了注册表里的旧路径）。
    ; 判据：$INSTDIR 仍等于默认位置 = 用户没传 /D。
    ReadRegStr $0 HKCU "Software\${APP_NAME}" "InstallDir"
    ${If} $0 != ""
    ${AndIf} "$INSTDIR" == "$LOCALAPPDATA\Programs\${APP_NAME}"
        StrCpy $INSTDIR $0
    ${EndIf}

    ; ★ 降级安装检测（2026-11-05）：包版本 < 已装版本时弹窗确认。
    ;   背景：用户拿 0.8.09 包覆盖 0.8.11 实测出"注册表 0.8.09 + 主程序 0.8.11"
    ;   的半破状态。静默模式（更新器驱动、版本恒 >= 已装）跳过提示直接装。
    ;   ${VersionCompare}：0=相等 1=第一个(包)新 2=第二个(已装)新
    ReadRegStr $3 HKCU "${UNINST_KEY}" "DisplayVersion"
    ${If} $3 != ""
        ${VersionCompare} "${APP_VERSION}" "$3" $4
        ${If} $4 == 2
            ${IfNot} ${Silent}
                MessageBox MB_YESNO|MB_ICONEXCLAMATION|MB_DEFBUTTON2 \
                    "检测到降级安装：本安装包是 v${APP_VERSION}，而$\r$\n$\r$\n已安装的版本是 v$3（更新）。$\r$\n$\r$\n降级会覆盖程序文件（用户配置与模型不受影响）。$\r$\n确定要继续吗？" \
                    IDYES dgContinue IDNO dgAbort
                dgAbort:
                    Abort
                dgContinue:
            ${EndIf}
        ${EndIf}
    ${EndIf}

    ; 静默安装（自动更新）一律先结束运行中的进程，不依赖 tasklist 输出解析。
    ; 2026-11-04 实测事故：旧实现 StrCpy 取 13 字符，而 '"ComfyHub.exe"' 是 14 字符，
    ; 比较永远不成立 → 进程没被杀 → 覆盖 ComfyHub.exe 失败 →
    ; 装成"新 _internal + 旧 exe"的半破状态（升级完版本号还是旧的）。
    ${If} ${Silent}
        nsExec::ExecToStack 'taskkill /IM ${APP_EXE} /F'
        Pop $0
        Pop $1
        Sleep 2000
    ${Else}
        nsExec::ExecToStack 'tasklist /FI "IMAGENAME eq ${APP_EXE}" /NH /FO CSV'
        Pop $0
        Pop $1
        StrCpy $2 $1 14
        ${If} $2 == '"${APP_EXE}"'
            MessageBox MB_YESNO|MB_ICONQUESTION \
                "${APP_NAME} 正在运行。安装前需要先关闭它。$\r$\n$\r$\n现在自动结束它并继续？" \
                IDYES askKill IDNO abortInstall
            abortInstall:
                Abort
            askKill:
                nsExec::ExecToStack 'taskkill /IM ${APP_EXE} /F'
                Pop $0
                Pop $1
                Sleep 2000
        ${EndIf}
    ${EndIf}
FunctionEnd

; ---------- 安装内容（不再让用户勾选：全装）----------
Section "ComfyHub 主程序" SEC_CORE
    SectionIn RO
    SetOutPath "$INSTDIR"
    ; ★ 确定性覆盖（2026-11-05）：解压前先清空旧 _internal / docs，
    ;   安装后目录精确等于本版本文件集 —— 升级/降级都不残留旧文件，
    ;   杜绝"新 exe + 旧 _internal"（0.8.10 事故）之类的混合状态。
    ;   进程已在 .onInit 结束，此处不应有文件锁；系统 rd 批量删比
    ;   RMDir /r 快几十倍（实测见卸载段），rd 失败用 RMDir 兜底。
    nsExec::ExecToStack 'cmd /c rd /s /q "$INSTDIR\_internal"'
    Pop $0
    Sleep 200
    RMDir /r /REBOOTOK "$INSTDIR\_internal"
    nsExec::ExecToStack 'cmd /c rd /s /q "$INSTDIR\docs"'
    Pop $0
    RMDir /r /REBOOTOK "$INSTDIR\docs"
    File /r "${SRC_DIR}\*.*"
    File "..\LICENSE"
    File "..\THIRD_PARTY_LICENSES.txt"
    File "..\docs\CLI.md"
    File "..\docs\DISCLAIMER_unicode.txt"
    WriteRegStr HKCU "Software\${APP_NAME}" "InstallDir" "$INSTDIR"
    WriteRegStr HKCU "Software\${APP_NAME}" "Version" "${APP_VERSION}"
    WriteUninstaller "$INSTDIR\Uninstall.exe"

    WriteRegStr HKCU "${UNINST_KEY}" "DisplayName" "${APP_NAME_CN}"
    WriteRegStr HKCU "${UNINST_KEY}" "DisplayVersion" "${APP_VERSION}"
    WriteRegStr HKCU "${UNINST_KEY}" "Publisher" "${APP_PUBLISHER}"
    WriteRegStr HKCU "${UNINST_KEY}" "DisplayIcon" "$INSTDIR\${APP_EXE}"
    WriteRegStr HKCU "${UNINST_KEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
    WriteRegStr HKCU "${UNINST_KEY}" "InstallLocation" "$INSTDIR"
    WriteRegStr HKCU "${UNINST_KEY}" "URLInfoAbout" "${APP_URL}"
    ; 控制面板「帮助链接」旁再挂一条更新地址，指向 GitHub Releases（国内可走加速镜像）
    WriteRegStr HKCU "${UNINST_KEY}" "URLUpdateInfo" "${APP_URL_GH}/releases"
    WriteRegDWORD HKCU "${UNINST_KEY}" "NoModify" 1
    WriteRegDWORD HKCU "${UNINST_KEY}" "NoRepair" 1
    ${GetSize} "$INSTDIR" "/S=0K" $0 $1 $2
    IntFmt $0 "0x%08X" $0
    WriteRegDWORD HKCU "${UNINST_KEY}" "EstimatedSize" "$0"
SectionEnd

Section "快捷方式与文档"
    CreateDirectory "$SMPROGRAMS\${APP_NAME}"
    CreateShortCut "$SMPROGRAMS\${APP_NAME}\${APP_NAME}.lnk" "$INSTDIR\${APP_EXE}" "" "$INSTDIR\${APP_EXE}" 0
    CreateShortCut "$SMPROGRAMS\${APP_NAME}\卸载 ${APP_NAME}.lnk" "$INSTDIR\Uninstall.exe"
    ; 桌面快捷方式改为完成页勾选项控制（CreateDesktopShortcut 函数）
SectionEnd

; 完成页勾选「创建桌面快捷方式」时执行
Function CreateDesktopShortcut
    CreateShortCut "$DESKTOP\${APP_NAME}.lnk" "$INSTDIR\${APP_EXE}" "" "$INSTDIR\${APP_EXE}" 0
    ; 调试：确认函数被调用与桌面路径
    FileOpen $9 "$PLUGINSDIR\..\debug_shortcut.txt" w
    FileWrite $9 "called. desktop=$DESKTOP instdir=$INSTDIR$\r$\n"
    FileClose $9
FunctionEnd

Section "文档"
    SetOutPath "$INSTDIR\docs"
    File "..\docs\COMPLIANCE.md"
    File "..\docs\COMPETITORS.md"
    ; 版本更新简介（2026-11-15）：升级首启弹窗的数据源（app/whats_new.py）
    File "..\docs\RELEASE_*.md"
    SetOutPath "$INSTDIR"
SectionEnd

; ---------- 卸载 ----------
Function un.onInit
    ; 不再询问"确定要卸载吗"——从控制面板主动卸载已是明确意图
    ; 唯一的询问是卸载末尾的"是否同时删除配置目录"（默认删除）
FunctionEnd

Section "Uninstall"
    ; 结束进程并**等待它真正退出**（否则文件句柄未释放，删除会静默失败）
    nsExec::ExecToStack 'taskkill /IM ${APP_EXE} /F'
    Pop $0
    StrCpy $1 0
    wait_loop:
        Sleep 500
        IntOp $1 $1 + 1
        nsExec::ExecToStack 'tasklist /FI "IMAGENAME eq ${APP_EXE}" /NH /FO CSV'
        Pop $0
        Pop $2
        ; 2026-11-05 修复：旧值 13 对 '"ComfyHub.exe"'(14 字符) 永不命中 →
        ; 等待循环形同虚设，与 .onInit 当年的 bug 同源
        StrCpy $3 $2 14
        ${If} $3 == '"${APP_EXE}"'
        ${AndIf} $1 < 20
            Goto wait_loop
        ${EndIf}
        Sleep 300        ; 再给句柄释放留一点时间

    Delete "$INSTDIR\${APP_EXE}"
    Delete "$INSTDIR\Uninstall.exe"
    Delete "$INSTDIR\LICENSE"
    Delete "$INSTDIR\THIRD_PARTY_LICENSES.txt"
    Delete "$INSTDIR\CLI.md"
    Delete "$INSTDIR\DISCLAIMER_unicode.txt"
    ; ★ 大量小文件（Qt _internal 有数千个）用系统 rd 批量删比 RMDir 快几十倍
    ;   （实测 NSIS 的 RMDir /r 删 118MB 要 5 分钟，rd 只要几秒）
    nsExec::ExecToStack 'cmd /c rd /s /q "$INSTDIR\_internal"'
    Pop $0
    Sleep 200
    RMDir /r /REBOOTOK "$INSTDIR\_internal"    ; rd 失败时兜底
    RMDir /r /REBOOTOK "$INSTDIR\docs"
    ; ---- 便携模式数据目录（exe 旁存在 data 文件夹时启用）----
    ;   含便携 Python/MinGit/备份/日志，可能几 GB → 同样走系统 rd 快删；
    ;   普通模式下不存在该目录，此段为空操作
    IfFileExists "$INSTDIR\data\*.*" 0 pdSkip
    nsExec::ExecToStack 'cmd /c rd /s /q "$INSTDIR\data"'
    Pop $0
    Sleep 200
    RMDir /r /REBOOTOK "$INSTDIR\data"         ; rd 失败时兜底
    pdSkip:
    RMDir "$INSTDIR"

    Delete "$DESKTOP\${APP_NAME}.lnk"
    Delete "$SMPROGRAMS\${APP_NAME}\${APP_NAME}.lnk"
    Delete "$SMPROGRAMS\${APP_NAME}\卸载 ${APP_NAME}.lnk"
    RMDir "$SMPROGRAMS\${APP_NAME}"

    ; ---------- 注册表彻底清理（2026-11-21 修复"卸载后仍有残留"）----------
    ; 根因：安装器写的是 Software\ComfyHub，而程序运行期 UI 状态走
    ;   QSettings("LeiMengStudio","ComfyHub") → Software\LeiMengStudio\ComfyHub，
    ;   两处不同名，原脚本只删了前者 → 残留扫描工具（Geek 等）报"残留痕迹"。
    DeleteRegKey HKCU "${UNINST_KEY}"                       ; 控制面板卸载项
    DeleteRegKey HKCU "Software\${APP_NAME}"                ; 安装器写的 InstallDir/Version
    DeleteRegKey HKCU "Software\${APP_PUBLISHER}\${APP_NAME}" ; QSettings 的 UI 状态
    ; 开机自启项（2026-12-08）：只删自己的值，不动 Run 键（里面是别人的启动项）
    DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "${APP_NAME}"
    ; 发布者父键只在"空"时删：同发布者将来若有别的产品不会被误伤
    DeleteRegKey /ifempty HKCU "Software\${APP_PUBLISHER}"

    ; Windows 兼容性助手（AppCompatFlags\...\Store）的清理放在段末尾，
    ; 见 cfgDone 之后的说明。

    ; ---- 配置目录：默认删除（用户要求），选"否"才保留 ----
    IfFileExists "$APPDATA\ComfyHub\*.*" 0 cfgDone
    IfSilent delCfg 0                          ; 静默模式 = 默认清理
    MessageBox MB_YESNO|MB_ICONQUESTION|MB_DEFBUTTON2 \
        "是否同时删除 ComfyHub 用户数据目录？$\r$\n$\r$\n注意：该目录不仅是配置，还含共享便携 Python / MinGit / PyTorch（可达数 GB）。$\r$\n删除后重装需重新下载这些组件；选「否」则全部保留，重装无需重新配置。" \
        IDYES delCfg IDNO keepCfg
    keepCfg:
        MessageBox MB_OK|MB_ICONINFORMATION \
            "配置目录已保留：$\r$\n$APPDATA\ComfyHub$\r$\n$\r$\n重装后无需重新配置。"
        Goto cfgDone
    delCfg:
        nsExec::ExecToStack 'cmd /c rd /s /q "$APPDATA\ComfyHub"'
        Pop $0
        RMDir /r /REBOOTOK "$APPDATA\ComfyHub"
    cfgDone:
    ; ---- Windows 兼容性助手记录（放在最后，避免被重新写回）----
    ; Windows 会在 exe 启动时把完整路径写进
    ;   AppCompatFlags\Compatibility Assistant\Store
    ; 所以要等本卸载程序跑完前面那些耗时操作后再删，才不会被补写回来。
    ; 不清的话，Geek 之类扫描工具永远点名 ComfyHub.exe / Uninstall.exe。
    DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\AppCompatFlags\Compatibility Assistant\Store" "$INSTDIR\${APP_EXE}"
    DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\AppCompatFlags\Compatibility Assistant\Store" "$INSTDIR\Uninstall.exe"
    ; 用户手动给 exe 设过"兼容模式"时才会存在的 Layers 值
    DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\AppCompatFlags\Layers" "$INSTDIR\${APP_EXE}"
    DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\AppCompatFlags\Layers" "$INSTDIR\Uninstall.exe"
SectionEnd
