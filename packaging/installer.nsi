Target amd64-unicode
Unicode true
RequestExecutionLevel user
ManifestDPIAware true
SetCompressor /SOLID lzma
SetCompressorDictSize 16
SetDatablockOptimize on
!include "MUI2.nsh"
!include "LogicLib.nsh"
!include "version.nsh"
!define RECORD "Software\Microsoft\Windows\CurrentVersion\Uninstall\DigitalFilm"
!define APPDIR "$LOCALAPPDATA\Programs\Digital Film"
Name "Digital Film"
OutFile "../dist/Digital-Film-Setup-${VERSION}-x64.exe"
InstallDir "${APPDIR}"
VIProductVersion "${VERSION}.0"
VIAddVersionKey /LANG=1033 "ProductName" "Digital Film"
VIAddVersionKey /LANG=1033 "FileDescription" "Digital Film Setup for Windows x64"
VIAddVersionKey /LANG=1033 "FileVersion" "${VERSION}"
VIAddVersionKey /LANG=1033 "LegalCopyright" "Digital Film contributors"
!define MUI_ICON "DigitalFilm.ico"
!define MUI_UNICON "DigitalFilm.ico"
!define MUI_ABORTWARNING
!define MUI_WELCOMEPAGE_TITLE "Install Digital Film"
!define MUI_WELCOMEPAGE_TEXT "Develop RAW photos with 19 film stocks, seven infrared looks and independent grain controls.$\r$\n$\r$\nSetup includes the image processor and its own Python runtime. It installs for your Windows account only. Your originals and exports stay in their current folders.$\r$\n$\r$\nClose any open Digital Film windows before continuing."
!insertmacro MUI_PAGE_WELCOME
!define MUI_COMPONENTSPAGE_SMALLDESC
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_RUN "$INSTDIR\DigitalFilm.exe"
!define MUI_FINISHPAGE_RUN_TEXT "Open Digital Film"
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

; Keep /D overrides and relocated uninstallers away from user-selected directories.
Function .onInit
  SetShellVarContext current
  StrCpy $INSTDIR "${APPDIR}"
  IfFileExists "$INSTDIR\*.*" 0 ready
  IfFileExists "$INSTDIR\Uninstall.exe" ready
  MessageBox MB_ICONSTOP|MB_OK "A different or incomplete installation exists at $INSTDIR. Move it aside before installing." /SD IDOK
  Abort
  ready:
FunctionEnd

Section "Digital Film and Start menu shortcut" Editor
  SectionIn RO
  SetShellVarContext current
  SetRegView 64
  SetOutPath "$INSTDIR"
  DetailPrint "Installing the editor and image processor..."
  File /r "..\build\payload\*"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  DetailPrint "Checking the RAW decoder, JPEG writer and 16-bit TIFF writer..."
  nsExec::ExecToLog /TIMEOUT=120000 '"$INSTDIR\runtime\python.exe" -B "$INSTDIR\app\desktop.py" --self-test'
  Pop $0
  StrCmp $0 "0" passed
  MessageBox MB_ICONSTOP|MB_OK "The installed editor did not pass its image processing test. Open Show details for the error. Run $INSTDIR\Uninstall.exe to remove it." /SD IDOK
  SetErrorLevel 1
  Abort
  passed:
  CreateShortCut "$SMPROGRAMS\Digital Film.lnk" "$INSTDIR\DigitalFilm.exe" "" "$INSTDIR\DigitalFilm.exe" 0
  WriteRegStr HKCU "${RECORD}" "DisplayName" "Digital Film"
  WriteRegStr HKCU "${RECORD}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${RECORD}" "DisplayIcon" "$INSTDIR\DigitalFilm.exe"
  WriteRegStr HKCU "${RECORD}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${RECORD}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegStr HKCU "${RECORD}" "QuietUninstallString" '"$INSTDIR\Uninstall.exe" /S'
  WriteRegDWORD HKCU "${RECORD}" "NoModify" 1
  WriteRegDWORD HKCU "${RECORD}" "NoRepair" 1
  WriteRegDWORD HKCU "${RECORD}" "EstimatedSize" ${PAYLOAD_KB}
SectionEnd

Section /o "Desktop shortcut" DesktopLink
  SetOutPath "$INSTDIR"
  CreateShortCut "$DESKTOP\Digital Film.lnk" "$INSTDIR\DigitalFilm.exe" "" "$INSTDIR\DigitalFilm.exe" 0
  WriteRegDWORD HKCU "${RECORD}" "DesktopShortcut" 1
SectionEnd

!insertmacro MUI_FUNCTION_DESCRIPTION_BEGIN
  !insertmacro MUI_DESCRIPTION_TEXT ${Editor} "Install the offline editor in your local Programs folder. Launch it from the Start menu."
  !insertmacro MUI_DESCRIPTION_TEXT ${DesktopLink} "Also add a Digital Film shortcut on the desktop."
!insertmacro MUI_FUNCTION_DESCRIPTION_END

Section "Uninstall"
  SetShellVarContext current
  SetRegView 64
  StrCpy $INSTDIR "${APPDIR}"
  SetOutPath "$TEMP"
  IfFileExists "$INSTDIR\runtime\python312.dll" 0 remove
  ClearErrors
  Delete "$INSTDIR\runtime\python312.dll"
  IfErrors 0 remove
  MessageBox MB_ICONSTOP|MB_OK "Close Digital Film, wait a few seconds, then try again." /SD IDOK
  SetErrorLevel 1
  Abort
  remove:
  ReadRegDWORD $0 HKCU "${RECORD}" "DesktopShortcut"
  StrCmp $0 1 0 +2
    Delete "$DESKTOP\Digital Film.lnk"
  Delete "$SMPROGRAMS\Digital Film.lnk"
  DeleteRegKey HKCU "${RECORD}"
  ; Generated at build time. Remove only files shipped in this version.
  !include "..\build\remove.nsh"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
SectionEnd
