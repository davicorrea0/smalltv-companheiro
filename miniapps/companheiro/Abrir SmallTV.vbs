Set fso = CreateObject("Scripting.FileSystemObject")
Set sh = CreateObject("WScript.Shell")
dir = fso.GetParentFolderName(WScript.ScriptFullName)
scriptPath = dir & "\companheiro.py"

Function AcharPythonW()
  Dim bases, b, fld, subf, cand
  bases = Array( _
    sh.ExpandEnvironmentStrings("%LOCALAPPDATA%") & "\Programs\Python", _
    sh.ExpandEnvironmentStrings("%ProgramFiles%"), _
    sh.ExpandEnvironmentStrings("%ProgramW6432%") _
  )
  For Each b In bases
    If fso.FolderExists(b) Then
      For Each subf In fso.GetFolder(b).SubFolders
        If LCase(Left(subf.Name, 6)) = "python" Then
          cand = subf.Path & "\pythonw.exe"
          If fso.FileExists(cand) Then
            AcharPythonW = cand
            Exit Function
          End If
        End If
      Next
    End If
  Next
  AcharPythonW = ""
End Function

pyw = AcharPythonW()
On Error Resume Next
If pyw <> "" Then
  sh.Run """" & pyw & """ """ & scriptPath & """", 0, False
Else
  sh.Run "pythonw.exe """ & scriptPath & """", 0, False
End If
If Err.Number <> 0 Then
  Err.Clear
  sh.Run "pyw.exe -3 """ & scriptPath & """", 0, False
End If
If Err.Number <> 0 Then
  MsgBox "N" & ChrW(227) & "o encontrei o Python 3 neste PC." & vbCrLf & vbCrLf & _
         "1. Instale o Python 3 (python.org/downloads)." & vbCrLf & _
         "2. No terminal, rode: py -m pip install pillow==12.3.0" & vbCrLf & _
         "3. Abra este arquivo de novo." & vbCrLf & vbCrLf & _
         "Guia: github.com/davicorrea0/smalltv-companheiro", _
         vbExclamation, "SmallTV Companheiro"
End If
On Error GoTo 0
