@echo off
:: Xin quyen Administrator de Windows cho phep gui phim SendInput vao game
powershell -Command "Start-Process -FilePath 'python' -ArgumentList '\"%~dp0app.py\"' -Verb RunAs"
