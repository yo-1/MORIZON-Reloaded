# MORIZON Reloaded

MORIZON Reloadedは、林業の収益性と山地災害リスクの両面から森林管理の方向性を検討するQGIS用森林ゾーニング支援プラグインです。

**GitHub最新Release: [v2.3.5](https://github.com/yo-1/MORIZON-Reloaded/releases/tag/v2.3.5) ／ QGIS公式公開版: v2.3.5**

2026-11-17確認。v2.3.5はGitHubで公開済みで、QGIS公式でも承認・公開済み（Latest stable version）です。GitHubでの公開とQGISの承認は別工程です。mainのプラグイン版表示は2.3.5です。v2.3.5の配布ZIPはGitHub Release添付ZIPとSHA-256の一致を確認済みです。なおv2.3.4はQGISのSecurity Scanでブロックされたためポータルから削除し、v2.3.5に差し替えました。

林野庁の委託事業を通じて開発・公開された森林ゾーニング支援ツール「もりぞん（MORIZON）」を基礎として、現行QGISで利用できるよう互換性対応を行っています。原版の分析ロジック、計算体系および判定条件を原則として維持し、利用できなくなった処理基盤やAPIを再実装しています。

MORIZON Reloadedは、原版を基礎としてyo-1が個人的な技術的取組として作成・維持する、独立した非公式の互換性対応版です。日本森林技術協会または林野庁による公式改修版、公式リリース、保証もしくはサポート対象ではありません。

全国のDEMを活用した森林ゾーニングの利活用事例として、森林情報オープン化検討委員会その他の説明・研修等で紹介できます。将来的な公式採用、管理主体への移管または組織的な継続開発については、関係者間で別途協議するものとします。

## 対象環境

- QGIS 3.44.x Solothurn／QGIS 4.x（4.xはWindows実機検証待ち。検証完了まで `metadata.txt` の対応上限は3.99のまま）
- Windows
- QGIS同梱Python 3.12系
- QGIS Processing、GDAL、NumPy、matplotlib
- 「集材作業効率」の標準地形処理および「保全対象を含む流域」の作成では、QGISで利用可能なGRASS Providerが必要です。

`metadata.txt`の最小QGIS版は3.44です。v2.4.0でQGIS 4.x（Qt6）対応を入れ、Linux上のQGIS 3.44.14／4.2.3で読み込みと画面表示を確認しています。**Windows実機での動作確認を行った環境は、現時点ではWindows + QGIS 3.44（Python 3.12.15）のみで、Windows + QGIS 4.xは検証待ちです。**

v2.3.2／v2.3.3のプラグインコードには、Python 3.12で追加された構文（PEP 701、f-string内の同種引用符・複数行にわたる式）を使用しているファイルがあり、**Python 3.11以下では読み込み時に構文エラーになります**（確認済み）。QGISが実際に使用するPythonの版はOS・配布形態によって異なるため、**「QGIS 3.40系だから非対応」とは判断できません**。実際にPython 3.11以下と組み合わさる場合にのみ構文エラーになります（例: GitHub Actions上のDebian trixie向けQGIS 3.40.6パッケージはPython 3.13を使用しており、本プラグインの読み込みに成功することを確認しています）。お使いの環境のPython版が不明な場合は、QGISのPythonコンソールで`import sys; print(sys.version)`を実行して確認してください（詳細は開発リポジトリの`docs/OPEN_ISSUES.md` O-37）。

### 入力ファイルパスの制約

要素計算の入力ファイル（DEM・NPP・SRAD・VTEX・建物ポリゴン・既設路網ライン・作業システムCSV）のパスに、**日本語（全角文字）を含めることはできません**。含まれている場合、「〇〇のファイルパスに全角文字列が含まれています」というエラーが表示され、実行がブロックされます（原版から継承された仕様）。半角スペースを含むパスは問題ありません。日本語を含むフォルダ名・ファイル名は避けてください。

## 既知の制限事項

- **スコアリングタブのQML生成が、ごくまれに失敗することがあります**（エラー文言「QML内に連続値カラーランプ（colorrampshader/item）が見つかりません」）。発生条件・原因は未確定です（断続的に一度のみ観測、以降は複数回の実機テストで再現せず）。発生した場合は、該当要素を要素計算タブで再計算してください。引き続き監視中の既知事項です（詳細は開発リポジトリの`docs/OPEN_ISSUES.md` O-19）。
- **旧版（原版）MORIZONの実行結果との定量的な一致確認（混同行列による比較）は未実施です**。個々の計算式の修正（地利・地形の複雑さ）は、実際のSAGA/GRASSの算出結果と直接突き合わせて安全性を確認済みですが、六要素・スコアリング・ゾーニング・集計を通した最終結果を、実際に原版MORIZONを動かして得た出力と比較する作業は行っていません（旧版を動かすための環境・データが別途必要なため）。
- GRASS Processing Providerが無効な状態での事前チェック（エラー案内の表示）は、コードレビューでの確認にとどまり、実機での動作確認はしていません。
- **既存プロジェクトで要素を再計算すると、乗算ブレンド表示の要素レイヤーがゾーニング図より上に積まれ、地図が暗く見えることがあります**（表示上の重なりの問題で、計算結果自体には影響しません）。確認したいレイヤーだけを表示し、不要な要素レイヤーは非表示にすることをお勧めします。

## ログ確認方法（処理が止まった・失敗したように見える場合）

要素計算・スコアリング・ゾーニング・集計・ダイアログ表示時のしきい値初期値算出の各工程は、QGISの`MORIZON`ログタブに開始・完了・所要秒数を記録します。QGISの画面が2秒以上応答しなかった場合も自動で検知・記録します（`UIスレッドが約N秒応答していませんでした`）。MORIZON自身の処理区間と重ならず、MORIZONのダイアログも閉じていて処理中でもない停止は、`INFO`（MORIZON以外の要因の可能性が高いという扱い）として記録され、それ以外は`WARNING`のままです。

問い合わせの際は、以下の手順でログを確認・共有してください。

1. QGISの **表示 → パネル → ログメッセージ** を開きます。
2. `MORIZON`タブを選択します。
3. 操作を1つずつ実行し、最後に表示された行（`開始`/`START`のまま`完了`/`DONE`が出ていない工程）、経過秒、エラーまたはトレースバックを記録します。`WARNING`で`UIスレッドが約N秒応答していませんでした`が出た場合は、その行の`重なった計測区間`と、直前直後の行を合わせて共有してください。

通常の業務データへ適用する前に、配布サンプルデータ（または`test_data/ZoningKit_SYNTH/`、GPL-3.0-onlyで再配布可能な合成データ）で動作を確認することをお勧めします。

### 動作に影響しない既知のログメッセージ

サンプルデータでの実行（QGIS 3.44 / Windows）で確認された、結果に影響しないメッセージです。

| ログ（タブ） | 内容 | 対応 |
|---|---|---|
| `Concurrent mapset locking is not supported on Windows`（プロセシング） | GRASSのWindows版で常に出る警告 | 不要 |
| `ERROR 6: ...SetColorTable() only supported for Byte or UInt16 bands in TIFF format`（プロセシング、`CRITICAL`表示） | GRASS `r.neighbors` の出力（Float32）をProcessingが `r.out.gdal` で書き出す際、色テーブルだけが書けない。直後に `r.out.gdal complete ... created` が出てラスター本体は作成される | 不要（集材作業効率の起伏量方式で `ruggedness_min.tif` / `ruggedness_max.tif` に対して出る） |
| `入力ラスタは浮動小数点型で、ゾーンヒストグラムのアルゴリズムに適していません`（プロセシング） | ゾーニングラスタがFloat32で書き出されるため。値は1〜4の整数で作られる | 不要。ただし集計ログに`count列が不足しています`の警告が出た場合は、該当クラスが集計範囲に存在しない可能性があります |
| `DeprecationWarning`（Python警告） | QGIS APIの非推奨警告。現状は動作する | 将来のQGISで問題になり得るため、別途修正予定 |

## インストール

1. 配布ZIPを展開しないで保存します。
2. QGISを起動します。
3. **プラグイン → プラグインの管理とインストール → ZIPからインストール**を開きます。
4. 配布ZIPを指定してインストールします
5. サンプルデータ・座標系毎データは、G空間情報センターよりダウンロードしてください。

ZIP内部のプラグインフォルダ名は、原版との互換性維持のため`MORIZON`です。

## 基本的な処理順

1. DEMおよび必要な入力データを準備
2. 各YOUSOを作成
3. 収益性スコアリング
4. 災害リスクスコアリング
5. 収益性・災害リスク判定
6. 4象限ゾーニング
7. 必要に応じて集計・印刷レイアウトを作成

入力データの種類、形式、座標参照系、パラメータおよび判定方法は、林野庁が公開する「もりぞん」操作マニュアルを確認してください。

## 原版からの主な互換性対応

- PyQt5直接importを`qgis.PyQt`へ変更
- 旧ProcessingアルゴリズムIDおよびProvider構成への対応
- SAGA/GRASS依存処理の現行QGIS、GDAL、NumPy等による安定化
- 一時ファイル、Windowsファイルロックおよび再実行への対応
- 入出力レイヤの自動設定とUI調整（QGIS 3.44／4.x両対応）

これらは実装基盤の互換性対応であり、森林ゾーニング手法を新たに設計するものではありません。

操作方法は、林野庁が公開する「もりぞん」操作マニュアルに準拠しています。

## ライセンス

本ソフトウェアはGNU General Public License version 3（GPL v3）の条件で利用、改変および再頒布できます。詳細は`LICENSE`を参照してください。

ライセンス選択は、G空間情報センターの林野庁公式配布ページが「もりぞん」ツール全体について示すGPL v3の利用・改変・再頒布条件に基づきます。原版の著作権表示およびReloadedでの改変表示は`NOTICE`を参照してください。

## 名称と関係

- Original project: MORIZON
- Compatibility port: MORIZON Reloaded
- Original implementation: MIERUNE Inc.（原版ソースに記載）
- Development and Reloaded modifications: yo-1（個人的な技術的取組）
- Official Japan Forest Technology Association / Forestry Agency modification: No
- Future official adoption or transfer: Subject to separate consultation

## 免責

本ソフトウェアは、適用法令で認められる範囲において無保証で提供されます。解析結果は、使用するデータ、座標参照系、解像度、パラメータおよび実行環境の影響を受けます。森林管理、災害リスク評価その他の意思決定では、現地条件、最新資料および専門的判断と併せて利用してください。

## 関連情報

- 林野庁「もりぞん」紹介ページ: https://www.rinya.maff.go.jp/j/seibi/sagyoudo/romou.html
- 森林ゾーニング支援ツール「もりぞん」操作マニュアル「森林ゾーニングの手引き」（R8.3改訂版）: https://www.geospatial.jp/ckan/dataset/rinya-morizon-dateset/resource/a4d0ae9c-36e8-48c6-8474-3d1d4312e061
- 公式配布ページ G空間情報センター 森林ゾーニング支援ツール「もりぞん」: https://www.geospatial.jp/ckan/dataset/rinya-morizon-dateset
- MORIZON Reloadedリポジトリ: https://github.com/yo-1/MORIZON-Reloaded
- 不具合報告: https://github.com/yo-1/MORIZON-Reloaded/issues
- 変更履歴: `CHANGELOG.md`
- 著作権・帰属: `NOTICE`

## 次の段階へ：Morizon Next

本プラグインは、公式マニュアルの手順どおりに進めるための再実装です。データの自動取得（DEM・地位指数・建物・道路）、作業システムの編集、解析の保存・再開など、さらに進んだ使い方をしたい場合は、独立した継続開発版である [Morizon Next](https://plugins.qgis.org/plugins/morizon_next/)（政井秀治氏）もあります。まず本プラグインで公式手順に慣れ、必要に応じてNextへ進む使い方を想定しています。

## 支援について

このプラグインは個人で開発・公開しています。役に立ったと感じたら、[GitHub Sponsors](https://github.com/sponsors/yo-1) からの任意の支援をいただけると励みになります。支援の有無で機能やサポートに差はありません。

Support: This plugin is developed and maintained by an individual. If it helps your work, a voluntary contribution via [GitHub Sponsors](https://github.com/sponsors/yo-1) is welcome. Support does not affect features or support priority.
