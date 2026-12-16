@echo off
setlocal
where /Q fxc || (
    echo Run this script from a Visual Studio Developer Command Prompt with the Windows SDK installed.
    exit /b 1
)
set "opts=/T cs_5_0 /E main /nologo /WX /Ges /Zpc /Qstrip_reflect /Qstrip_debug"
set "out=bin\data\shaders"
if not exist "%out%\" mkdir "%out%" || exit /b 1
fxc shaders\tex2vid.hlsl %opts% /D AV_PIX_FMT_NV12=1 /Fo "%out%\convert_nv12" || exit /b 1
fxc shaders\tex2vid.hlsl %opts% /D AV_PIX_FMT_YUV422P=1 /Fo "%out%\convert_yuv422" || exit /b 1
fxc shaders\tex2vid.hlsl %opts% /D AV_PIX_FMT_YUV444P=1 /Fo "%out%\convert_yuv444" || exit /b 1
fxc shaders\motion_sample.hlsl %opts% /Fo "%out%\mosample" || exit /b 1
fxc shaders\downsample.hlsl %opts% /Fo "%out%\downsample" || exit /b 1
exit /b 0
