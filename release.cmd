@echo off
setlocal
pushd "%~dp0" || exit /b 1
msbuild deps\minhook\build\VC16\MinHookVC16.sln /t:libMinHook /p:Configuration=Release /p:Platform=x64 /nologo || goto :failed
msbuild svr.slnx /m /p:Configuration=Release /p:Platform=x64 /nologo %* || goto :failed
call tools\build_shaders.cmd || goto :failed
for %%F in (avcodec-62.dll avformat-62.dll avutil-60.dll swresample-6.dll) do (
    copy /y "deps\ffmpeg\bin\%%F" "bin\%%F" >nul || goto :failed
)
popd
exit /b 0
:failed
popd
exit /b 1
