Target amd64-unicode
Unicode true
RequestExecutionLevel user
ManifestDPIAware true
SilentInstall silent
AutoCloseWindow true
Name "Digital Film"
OutFile "../build/payload/DigitalFilm.exe"
Icon "DigitalFilm.ico"
!include "FileFunc.nsh"
!include "version.nsh"
VIProductVersion "${VERSION}.0"
VIAddVersionKey /LANG=1033 "ProductName" "Digital Film"
VIAddVersionKey /LANG=1033 "FileDescription" "Digital Film RAW editor"
VIAddVersionKey /LANG=1033 "FileVersion" "${VERSION}"
VIAddVersionKey /LANG=1033 "LegalCopyright" "Digital Film contributors"

Section
  SetOutPath "$EXEDIR"
  StrLen $0 $CMDLINE
  IntCmp $0 1000 tooLong run tooLong
  tooLong:
    MessageBox MB_OK|MB_ICONINFORMATION "Open this group with Open photo in the editor."
    StrCpy $1 ""
    Goto launch
  run:
    ${GetParameters} $1
  launch:
    ClearErrors
    Exec '"$EXEDIR\runtime\pythonw.exe" -B "$EXEDIR\app\desktop.py" $1'
    IfErrors 0 done
    MessageBox MB_OK|MB_ICONSTOP "Digital Film could not start. Run the installer again to repair it."
    SetErrorLevel 1
  done:
SectionEnd
