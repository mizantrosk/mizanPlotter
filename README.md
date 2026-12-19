# mizanPlotter - Write Easy

**Windows · Python 3.10+ · Русский / English · 0.4.7**

Turn plain text and documents into pen strokes for a GRBL-compatible handwriting plotter. Arrange notes on squared A5 pages or notebook spreads, simulate the path and resume USB jobs by row.

**Автор / Author** — mizantrosk (Tom Vyzov) · [Telegram @mizantrosk](https://t.me/mizantrosk)

## 0.4.7

После задания нуля и двух коротких проб можно выбрать «Писать без обхода». Для новой укладки сначала проверьте границы. При закрытии сохраняются настройки страницы и почерк, после подключения — порт и быстрый режим. Поворот и ход сохраняются отдельно для листа и разворота. Не вводите ход больше физически доступного.

After zeroing and confirming both short jogs, choose Write without dry run for familiar layouts. Check bounds after changes. Single sheets and spreads remember rotation and travel separately. Confirm the actual available travel at each origin.

## Быстрый старт

1. Распакуйте архив в доступную для записи папку. Нужен Python 3.10+ с Tkinter.
2. Запустите **Start.cmd** и выберите **Демо симуляции**. Подключать плоттер для этого не нужно.
3. Для настоящего текста загрузите свой однолинейный почерк GFont или JSON. В demo.json только А, Б, а и б.
4. Вставьте текст или откройте TXT либо DOCX. Для PDF с текстовым слоем и RTF запустите InstallDocs.cmd. Распознавания сканов нет.
5. Задайте размеры страницы, поля, шаг строк и поворот. Для клетки 5 мм начните с шага 5 мм. Выберите первый лист, сторону или весь разворот. Нажмите **Разместить текст** и проверьте симуляцию.
6. Для прямого подключения установите pyserial через InstallUSB.cmd. Перед первым письмом прочитайте раздел о безопасности.

В меню «Формат» доступны заголовки по центру, отступы и списки. Оформление Word переносится частично. Для нового листа используйте «Правка → Новая страница». Проект .tplot хранит текст и настройки. Почерк и журнал выполненных строк хранятся отдельно. После паузы оставьте ручку и тетрадь на месте. После переподключения заново проверьте ноль и последнюю строку на бумаге.

## English quick start

Extract to a writable folder on Windows. Install Python 3.10+ with Tkinter. Run **Start.cmd**, select **Language / Язык → English** and confirm the restart. Try **Simulation demo** without USB. Load your own single-line GFont or JSON handwriting for full documents. The demo contains only four Cyrillic letters.

Paste text or import TXT and DOCX. InstallDocs.cmd adds text PDF and RTF support. No OCR. Use Format for headings, lists and indents. Set margins, row pitch, rotation and the first side. Click **Lay out text**, then **Simulate**. Save a .tplot project before changing languages. Keep the font and progress folder separately. InstallUSB.cmd adds pyserial for direct writing.

## Безопасность / Safety

- Профиль рассчитан на GRBL, 115200 бод, подъём Z0, опускание Z4. Сначала проверьте совместимость без ручки. Задавайте только измеренный ход от красной точки. Проверьте направления пробами 3 мм, затем выполните обход с поднятой ручкой. При аварии остановите устройство и проверьте концевики.
- **Экспорт G-code и ZIP не учитывает переназначение осей USB**. Для экспорта используются X+ вправо и Y− вниз. Проверяйте команды перед отправкой.
- Verify GRBL compatibility, 115200 baud and pen lift Z0 / down Z4 without the pen installed. Measure available travel from the red origin. Check 3 mm probes and dry-run bounds before writing on scrap paper. Never bypass alarms. Exported G-code and ZIP use X+ right and Y− down regardless of USB mapping.
- Resume only with unchanged paper, power and position. After disconnecting, recheck origin and compare saved progress with the last physical row.

## Development

Python, Tkinter, Windows Batch and G-code. Developed with ChatGPT. Run tests on a desktop with Tkinter and pyserial using `python -m unittest discover`. Tests use simulated serial ports.

© 2026 mizantrosk (Tom Vyzov). All rights reserved.
