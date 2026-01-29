@echo off
setlocal EnableDelayedExpansion

echo ================================
echo  Hytale Render Downloader
echo ================================
echo.

set /p NAME=Enter Hytale name: 

if "%NAME%"=="" (
    echo No name entered. Aborting.
    pause
    exit /b
)

REM Create folder
if not exist images (
    mkdir images
)

set /p RENDER=Choose render type (full/head/cape) [full]: 
if "%RENDER%"=="" set RENDER=full
if /I "%RENDER%"=="full" (
    set "BASE_PATH=https://hyvatar.io/render/full/"
) else if /I "%RENDER%"=="head" (
    set "BASE_PATH=https://hyvatar.io/render/"
) else if /I "%RENDER%"=="cape" (
    set "BASE_PATH=https://hyvatar.io/render/cape/"
) else (
    echo Unknown type '%RENDER%', defaulting to full
    set "BASE_PATH=https://hyvatar.io/render/full/"
)
set COUNT=1

if exist urls.txt del urls.txt

set /p STEP=Enter rotate step in degrees (1-5): 
if "%STEP%"=="" (
    set STEP=5
)
set /A TESTVAL=%STEP% >nul 2>&1
if %ERRORLEVEL% NEQ 0 (
    echo Invalid number, defaulting to 5
    set STEP=5
)
if %STEP% LSS 1 set STEP=1
if %STEP% GTR 5 set STEP=5
set /A STEP_SIZE=%STEP%
echo Using step size %STEP_SIZE% degrees

where curl >nul 2>&1
if %ERRORLEVEL%==0 (
    set "HAVE_CURL=1"
) else (
    set "HAVE_CURL=0"
)

echo.
echo Starting download...
echo.

REM rotate 0 till 180 (steg 5)
for /L %%R in (0,!STEP_SIZE!,180) do (
    echo Downloading rotate=%%R as !COUNT!.png
    set "URL=%BASE_PATH%!NAME!?size=448^&rotate=%%R^&v=!COUNT!"
    echo !URL! >> urls.txt
    if "!HAVE_CURL!"=="1" (
        curl -s -L "!URL!" -o "images\!COUNT!.png"
    ) else (
        powershell -Command "(New-Object System.Net.WebClient).DownloadFile('!URL!','images\\!COUNT!.png')"
    )
    set /A COUNT+=1
)

REM rotate -180 till 0 (steg 5)
for /L %%R in (-180,!STEP_SIZE!,0) do (
    echo Laddar rotate=%%R som !COUNT!.png
    set "URL=%BASE_PATH%!NAME!?size=448^&rotate=%%R^&v=!COUNT!"
    echo !URL! >> urls.txt
    if "!HAVE_CURL!"=="1" (
        curl -s -L "!URL!" -o "images\!COUNT!.png"
    ) else (
        powershell -Command "(New-Object System.Net.WebClient).DownloadFile('!URL!','images\\!COUNT!.png')"
    )
    set /A COUNT+=1
)

set TOTAL=!COUNT!-1

echo.
echo Download complete: !TOTAL! images.
echo.

REM Ask about GIF
set /p MAKEGIF=Create a GIF from the images? (y/n): 

if /I "%MAKEGIF%"=="y" (
    echo.
    echo Creating GIF...

    set FILES=
    for /L %%I in (1,1,!TOTAL!) do (
        set FILES=!FILES! images\%%I.png
    )

    echo Sanitizing URL list and removing stray spaces before '?'
    py -3 -c "import sys; s=open('urls.txt','r',encoding='utf-8').read(); s=s.replace(' ?','?'); open('urls.txt','w',encoding='utf-8').write(s)"
    echo Creating GIF from URL list (streaming in memory)
    set "SAFE_NAME=%NAME: =%"
    py -3 "%~dp0make_gif.py" --urls-file urls.txt --output "%SAFE_NAME%.gif" --delay-ms 60
    set "PYRC=!ERRORLEVEL!"
    if "!PYRC!"=="0" (
        echo.
        echo GIF created: %SAFE_NAME%.gif
        exit /b 0
    ) else (
        echo.
        echo ERROR: GIF could not be created by the Python script.
        echo Check that `tkinter` is available in your Python installation.
        echo Alternatively convert images to PPM and run again.
    )
) else (
    echo.
    echo GIF not created.
)
echo.
echo Done!
pause
