# Драйвер USB-RNDIS апарата MG

Інсталятор Windows (`HiveFirm-Kasa-<версія>.exe`) встановлює всі файли `*.inf` цієї теки
(разом із `.cat`/`.sys`, на які вони посилаються) командою `pnputil /add-driver … /install`.

Пакет драйвера виробника (Хелп Мікро, перелік документації: <https://gera-service.com.ua/ua/fiskalne-obladnannia/fiskalni-reiestratori/fiskalnii-reiestrator-mg-n707ts/>)
у репозиторії відсутній: покладіть його файли сюди й зберіть `agent/build.sh` заново.
Без нього Windows 10/11 використовує вбудований клас-драйвер RNDIS, якщо апарат його оголошує.
