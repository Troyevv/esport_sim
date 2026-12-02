# Сведения об источниках и правах

## Геометрия головы и выражения

FLAME (Faces Learned with an Articulated Model and Expressions), **FLAME 2023 Open**. Правообладатель модели — Max-Planck-Gesellschaft zur Förderung der Wissenschaften e.V., разработчик — Max Planck Institute for Intelligent Systems. Авторы — Tianye Li, Timo Bolkart, Michael J. Black, Hao Li, Javier Romero. Публикация *Learning a model of facial shape and expression from 4D scans*, SIGGRAPH Asia 2017. [Публикация](https://doi.org/10.1145/3130800.3130813) · [Страница модели](https://flame.is.tue.mpg.de/) · [Раздел Open Model License](https://flame.is.tue.mpg.de/modellicense.html) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)

Компактную производную опубликовал jwj1342 в LangerFace. Зафиксирована ревизия **d17181acb1a39fca4abee74412b0bcf32dcd7971**. Рядом с моделью сохранено исходное уведомление об авторстве. В нём описана ранняя общая часть двух файлов. Фактический BIN дополнительно содержит выражения и данные челюсти. [Уведомление автора](https://github.com/jwj1342/LangerFace/blob/d17181acb1a39fca4abee74412b0bcf32dcd7971/assets/flame_basis.NOTICE.md) · [Скрипт подготовки](https://github.com/jwj1342/LangerFace/blob/d17181acb1a39fca4abee74412b0bcf32dcd7971/tools/build_flame_basis.py) · [Описание исходных файлов](https://github.com/jwj1342/LangerFace/blob/d17181acb1a39fca4abee74412b0bcf32dcd7971/assets/flame/README.md)

Исходный NPZ имеет SHA-256 `e21caaa088de07b0c5aeefbcca070206fac31f1fc5522e1304d745d89adb63a6`, BIN — `bd54372750ae5aa312ac63134de9f03eacfa8a6da09cea92d376bb0c66127361`. Происхождение установлено по декларации автора, пути `flame2023_Open.pkl` в скрипте и точному совпадению общей геометрии в обоих дистрибутивах. Оригинальный архив MPI для побайтной сверки в этой среде был недоступен.

**Изменения в игре.** Из NPZ перепакованы только нейтральная сетка, индексы и 60 направлений формы. Первые 50 направлений выражения извлечены из BIN. Ориентиры MediaPipe, регрессор челюсти, веса рига и код приложения LangerFace в поставку не входят. Производные геометрические данные распространяются с атрибуцией **CC BY 4.0**. Игра добавляет собственные возрастные поправки мягких тканей, параметры телосложения, причёски, аксессуары, одежду и программное освещение.

MPI прямо разрешает коммерческое использование, адаптацию и распространение Open-модели с указанием авторства, ссылки на лицензию и изменений. Сохраните это уведомление и ссылки в поставке и титрах. Страница MPI также запрещает перечисленные там виды порнографического, ложного, вводящего в заблуждение и клеветнического применения. Портреты игры показывают условную внешность. Старая FLAME 2023 и отдельно лицензированные текстуры MPI в составе отсутствуют.

## Карты пигментации кожи

Четыре файла `atlas-*.png` содержат нормализованную вариацию цвета. Основа — системные скины MakeHuman, CC0 1.0. Использованы молодые и возрастные мужские и женские текстуры из CC0-пакета, в компактном представлении HumanForge, ревизия `b629cbc9106f0565c909c4fa15cd91e5c98b38cf`. Для подготовки взята фронтальная проекция CC0-меша MakeHuman, совмещены ориентиры век, носа, рта и челюсти, удалены общий цвет кожи и часть крупномасштабного освещения, края ослаблены. Лицевую геометрию задаёт FLAME. [Лицензия MakeHuman](https://static.makehumancommunity.org/about/license.html) · [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/) · [Атрибуция дистрибутива HumanForge](https://github.com/abdulrehman043/humanforge/blob/b629cbc9106f0565c909c4fa15cd91e5c98b38cf/LICENSE.ASSETS.md) · [Исходный набор](https://files2.makehumancommunity.org/asset_packs/makehuman_system_assets/makehuman_system_assets_cc0.zip)

Собственные скрипты генерации, процедурные пряди и рисунки ткани распространяются по лицензии проекта. Для сценария Blender действует отдельная лицензия, указанная ниже.

## Редакция Cycles · художественные материалы

Программный рендер использует геометрию FLAME 2023 Open из указанной выше производной. Базис и алгоритм идентичности перенесены без изменения. Для иллюстрации добавлены индивидуальные выражения в том же пространстве FLAME, поверхностная пигментация и рельеф, привязанные к голове волоски бровей и ресниц, полигональные пряди и собственные материалы. Генератор также создаёт рисунок, условный герб и складки формы. Эти изменения следует обозначать при распространении производных данных модели.

Файлы `grooms/*.npz` и `grooms/*.png` происходят из CC0-ресурсов MakeHuman в дистрибутиве HumanForge **b629cbc9106f0565c909c4fa15cd91e5c98b38cf**. Сетки распакованы, привязка вершин к телу вычислена в нейтральной позе MakeHuman, масштаб и ориентиры перенесены в систему координат головы FLAME. Исходные карты прозрачности и цвета уменьшены до 1024 px. На этих данных при рендере строятся дополнительные пряди по локальному направлению волокон. [Уведомление об ассетах](https://github.com/abdulrehman043/humanforge/blob/b629cbc9106f0565c909c4fa15cd91e5c98b38cf/LICENSE.ASSETS.md) · [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/)

| Ресурс | Автор или источник | Условия |
|---|---|---|
| short01, short02, short03, short04, afro01, bob01, bob02, long01, braid01, ponytail01 | Системные причёски MakeHuman | CC0 1.0 |
| culturalibre_hair_01, culturalibre_hair_02 | culturalibre | CC0 1.0 |
| toigo_blunt_bob, toigo_blunt_bob_with_bangs, toigo_curled_under_bob, toigo_inverted_bob_with_bangs | MargaretToigo | CC0 1.0 |
| rehmanpolanski_hair_bun_brown | RehmanPolanski, на основе MakeHuman ponytail01 | CC0 1.0 |
| cortu_straight_bangs | Cortu | CC0 1.0 |
| sonntag78_junglebook_hair | sonntag78 | CC0 1.0 |

В пакет входят исполняемые в Blender Python-сценарии и ресурсы. Сценарий `tools/portrait-reference/cycles.py`, вызывающий Python API Blender, выпущен под GPL-3.0-or-later. В архиве приложены его изменяемый исходный текст и [полный текст GPL](licenses/GPL-3.0.txt). GPL допускает коммерческое распространение при соблюдении её условий. Сценарий в репозитории описывает эталон для сравнения. Игровая сборка использует нативный модуль ниже. Права на результаты рендера определяются исходными материалами. OpenCV распространяется по Apache 2.0, основные библиотеки NumPy и SciPy — по BSD, Pillow 12.2 — по MIT-CMU. Уведомления для вложенных компонентов и лицензия resvg-py приложены к Windows ZIP. [Blender и лицензия](https://www.blender.org/about/license/) · [OpenCV](https://opencv.org/license/) · [NumPy](https://numpy.org/doc/stable/license.html) · [SciPy](https://scipy.org/about/) · [Pillow](https://pillow.readthedocs.io/en/stable/about.html#license)

В редакции Manager A карты прядей передают локальный контраст и прозрачность. Четыре короткие стрижки и растительность на лице процедурно привязаны к треугольникам FLAME. Форма использует независимый реестр клубной символики и источников ткани. [Правила для эмблем](../../docs/CLUB_BADGE_SOURCES.md) · [Клубная форма](../../docs/CLUBS_AND_KITS_R32.md)

## Нативный студийный модуль

Студийная библиотека C++ переносит материалы варианта A и распространяется под GPL-3.0-or-later. В комплекте Windows её исходники, обёртка Embree и сценарии сборки находятся в `portrait-source`. Embree распространяется по Apache-2.0, pybind11 — по BSD-3-Clause.

Цветопередача использует преобразование AgX из Blender 4.3.2. Исходная работа — Troy Sobotka, адаптация — Zijun Eary Zhou, Mark Faderbauer и Sakari Kapanen. Таблица в `assets/studio-view.npz` построена из конфигурации и исходной таблицы AgX с OpenColorIO 2.4.2. Исходные данные для её воспроизведения приложены в `tools/portrait-color`. [Конфигурация и данные](https://github.com/blender/blender/tree/v4.3.2/release/datafiles/colormanagement) · [Условия Blender](https://www.blender.org/about/license/) · [Лицензия Embree](https://github.com/RenderKit/embree/blob/master/LICENSE.txt)
