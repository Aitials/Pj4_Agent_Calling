"""项目自动化测试套件。

默认只跑 fast 套件（不写数据库、不发消息）：
    .venv/Scripts/python.exe -m test.run_all --suite fast

其他套件需要显式开启：
    RUN_DB_TESTS=1 .venv/Scripts/python.exe -m test.run_all --suite db
    RUN_INTEGRATION_TESTS=1 .venv/Scripts/python.exe -m test.run_all --suite integration
    ALLOW_REAL_NOTIFY=1 RUN_INTEGRATION_TESTS=1 .venv/Scripts/python.exe -m test.run_all --suite integration
    RUN_CHANNEL_TESTS=1 TEST_DINGTALK_USER_ID=<userId> .venv/Scripts/python.exe -m test.run_all --suite channels

所有套件默认禁止操作生产库；执行前请确认 .env 的 MYSQL_DATABASE 是测试库。
"""
