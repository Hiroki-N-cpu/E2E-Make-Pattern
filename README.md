# browser_operation

YAML で記述したブラウザ操作手順と正規表現風のパターン定義からテストケース一覧を一括展開し、Web ブラウザ上で自動実行・検証する Python ツールです。

## 特徴

- **単一パイプラインによる展開の一元化**：`loader.py` + `expander.py` が YAML からテストケース一覧（`list[TestCase]`）を事前生成し、ブラウザ実行・`--dry-run`・表出力（Markdown / TSV）のすべてで同じ一覧を利用します。
- **2種類の YAML 記法に対応**：直感的な**動詞キー記法**（`click:`, `fill:`, `select:`, `expect:`, `save:`）と、従来の **`A` / `O` / `VAL` 記法**の両方が使えます。
- **正規表現風のパターン文法 & 組み合わせ自動展開**：`lark` パーサーにより、`(funcA|funcB)` や `funcC{0,2}` のような記法と `loop` 内の配列を直積展開します。
- **`LABEL` と `when:` による条件付き期待結果**：配列や `Pattern` 呼び出しに `label:` を付け、`expect:`/`assert:` の `when:` で組み合わせごとに異なる期待結果を検証できます。
- **変数と動的値保存（`save:`）**：`${case_id}`, `${case_index}`, `${timestamp}` の組み込み変数や、`save:` で画面・URL から取り出した `${変数名}` を後続の操作・検証に使えます。
- **期待結果列付きの表・ツリー出力**：Markdown / TSV コンバータで、組み合わせ表に「期待結果」列を自動出力します。
- **実行状況の画面表示**：実行中はブラウザ左下に現在のパターン番号（例：`パターン 3 / 8 | click ...`）をフローティングバッジで表示します。

---

## セットアップ

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Web UI（React + Vite + TypeScript）をビルド・開発する場合は、`web_ui` 配下の npm 依存関係もインストールします（要 Node.js LTS）：

```powershell
cd web_ui
npm install
npm run build
cd ..
```

> [!NOTE]
> ブラウザ実行（`main_routine.py`）には Google Chrome が必要です（操作には `helium` を使用します）。`--dry-run` やコンバータ、Web UI でのケース閲覧・履歴閲覧、単体テストはブラウザなしで動作します。

---

## 使い方

### 1. ドライラン（静的検証・展開ケース数確認）

```powershell
.\.venv\Scripts\python.exe main_routine.py v2_demo.yml --dry-run
```

`--max-cases 500` のように展開上限も指定できます（デフォルト `1000`）。

### 2. ブラウザ自動操作・E2E テストを実行する

```powershell
.\.venv\Scripts\python.exe main_routine.py sample.yml
```

用意されている主なデモ／テストシナリオとテストランナー向けオプション：

```powershell
# v2 記法（動詞キー・LABEL・when・save・checkpoint・Expectations）を使ったシナリオ
.\.venv\Scripts\python.exe main_routine.py v2_demo.yml

# 条件・ケース番号で絞り込んで実行、結果を JSON レポートに出力
.\.venv\Scripts\python.exe main_routine.py v2_demo.yml --only flow=bug_triage --report artifacts/report.json
.\.venv\Scripts\python.exe main_routine.py v2_demo.yml --case 1 --case 4

# SQLite (runs.db) への履歴記録を無効化して実行
.\.venv\Scripts\python.exe main_routine.py sample.yml --no-db
```

- 実行中は 1 ケースで失敗・アサーションエラーが起きても全体を停止せず、失敗スクリーンショットを `artifacts/run_<id>/case_<index>_fail.png` に保存して後続ケースへ進みます。
- 実行結果はデフォルトでローカル SQLite（`runs.db`）に保存されます（全件 PASS で終了コード `0`、失敗ありで `1`）。

### 3. Web UI（FastAPI + SQLite + React）を起動する

展開されたテストケース一覧（パラメータ絞り込み・`Expectations`・Mermaid 図）、実行履歴、失敗時スクリーンショットの閲覧、および **画面からのテスト実行／中止** を行えます。

#### パターンA：ビルド済み UI を FastAPI 1 サーバーで配信する（通常利用）

```powershell
.\.venv\Scripts\python.exe -m uvicorn web_api.app:app --reload --port 8000
```

ブラウザで `http://127.0.0.1:8000` を開きます。

#### パターンB：React 開発サーバー（Vite HMR）＋ FastAPI を併用する

ターミナル1（バックエンド API）：

```powershell
.\.venv\Scripts\python.exe -m uvicorn web_api.app:app --reload --port 8000
```

ターミナル2（フロントエンド開発サーバー、`/api` と `/artifacts` を 8000 番へプロキシ）：

```powershell
cd web_ui
npm run dev
```

ブラウザで `http://localhost:5173` を開きます。

> [!TIP]
> データベース接続先は環境変数 `DATABASE_URL` で切り替え可能です（未設定時はローカルの `sqlite:///.../runs.db`）。将来チーム運用等で PostgreSQL を使う場合は `DATABASE_URL="postgresql://..."` を指定します。

### 4. シナリオをドキュメント・表・図に変換する

統合コマンド [convert.py](convert.py) で Markdown / TSV / Mermaid / Graphviz DOT を一括・個別に生成できます：

```powershell
# 形式を指定して出力 (-f md / tsv / mermaid / dot)
.\.venv\Scripts\python.exe convert.py v2_demo.yml -f md -o v2_demo.md

# 出力ファイルの拡張子 (.md / .tsv / .mmd / .dot) から形式を自動判定（-f 省略可）
.\.venv\Scripts\python.exe convert.py v2_demo.yml -o v2_demo.mmd

# 全4形式（.md / .tsv / .mmd / .dot）を一括出力
.\.venv\Scripts\python.exe convert.py v2_demo.yml -f all
```

（※ 各個別スクリプト `yml_md_converter.py` / `yml_tsv_converter.py` / `yml_mermaid_converter.py` / `yml_dot_converter.py` の直接実行も引き続き利用できます）

### 5. 単体テストを実行する

```powershell
.\.venv\Scripts\python.exe v2_pipeline_test.py
.\.venv\Scripts\python.exe web_api_test.py
```

---

## YAML の書き方

トップレベルに `URL`（任意）、`Setup`（任意）、`Functions`（任意）、`Patterns`（任意）、`Main`（必須）、`Teardown`（任意）、`Expectations`（任意）を記述します。

### 記述例（動詞キー記法 + `checkpoint` / `Expectations` + `LABEL` + `when:` + `save:`）

```yaml
URL: "https://my.redmine.jp/demo/"

Functions:
  - name: "login"
    main:
      - click: ログイン
      - fill:
          ログインID: manager
          パスワード: manager
      - click: ログイン

  - name: "bug_triage"
    main:
      - select: { Tracker: バグ }
      - fill:
          Subject: "[障害-${case_index}-${timestamp}] 画面確認"
          Description: "ケース: ${case_id}"

  - name: "feature_triage"
    main:
      - select: { Tracker: 機能 }
      - fill:
          Subject: "[要望-${case_index}-${timestamp}] 機能確認"

Patterns:
  - name: "ticket_flow"
    pattern: "(bug_triage|feature_triage)"

Main:
  - call: login
  - click: Projects
  - click: デモ用プロジェクト
  - label: issue_triage_loop
    loop:
      - click: Issues
      - click: New issue
      - wait: Create
      - call: { pattern: ticket_flow, label: flow }
      - select:
          Status: ["新規", "進行中"]
          label: status
      - click: Create
      - wait: 2
      - save: { var: issue_id, from: url, regex: "/issues/(\\d+)" }
      - checkpoint: after_create

Expectations:
  - at: after_create
    url: "/issues/${issue_id}"
    text: "created."
    not_text: "error"

  - at: after_create
    when: { flow: bug_triage, status: 進行中 }
    fields:
      Status: "進行中"
```

※ インラインの `expect:` / `assert:` や従来の `{"A": "click", "O": "ログイン"}` 形式もそのまま動作します。

### 主な動詞キーと機能

| キー | 説明 |
| :--- | :--- |
| `click` / `dblclick` | テキスト・ボタン・リンク・`title` 属性をクリック（配列指定で反復展開） |
| `fill` | `{ 項目名: 入力値 }` でテキスト入力（複数項目まとめ書き可） |
| `select` | `{ 項目名: 選択値 }` でセレクトボックス選択（配列指定で反復展開） |
| `wait` | 秒数（整数）または出現待ちテキスト（文字列）を指定 |
| `call` | `Function` 名または `Pattern` 名を呼び出し（`label:` 付与可） |
| `save` | URL（`from: url` + `regex`）、項目（`field`）、CSS（`css`）から値を取得し `${var}` に保存 |
| `checkpoint` | 手順上にチェックポイントを置き、`Expectations` の `at:` で期待結果を分離定義する |
| `expect` / `assert` | `url` / `text` / `not_text` / `fields` を検証（インライン・`Expectations` 両対応） |
| `label` | 配列項目・`Pattern` 呼び出し・`loop` の識別子（`when:` からの参照や表の列名に使用） |

### `Patterns` で使える記法

[pattern_grammar.lark](pattern_grammar.lark) で定義されている拡張正規表現風の文法が使えます。

| 記法 | 意味 | 例 |
| :--- | :--- | :--- |
| `関数名` | 英数字・アンダースコア（1〜30文字） | `funca` |
| `A\|B` | `A` または `B` のどちらかを実行 | `(funca\|funcb)` |
| `A B` | 半角スペース区切りで順番に連続実行 | `funca funcb` |
| `A{N}` | `A` をちょうど `N` 回繰り返す | `(funca\|funcb){2}` |
| `A{min,max}` | `A` を `min` 回〜 `max` 回繰り返す（`0` 可） | `funca{0,2}` |
| `( ... )` | グループ化 | `((funca\|funcb) funcc){1,2}` |

※ 有限個のテストパターンに展開するため、上限のない繰り返し（`*`, `+`, `{1,}` など）は使用できません。

---

## 主なファイル構成

| ファイル | 役割 |
| :--- | :--- |
| [model.py](model.py) / [loader.py](loader.py) / [expander.py](expander.py) | YAML 読込・正規化・静的検証・`TestCase` 一括展開のコアパイプライン |
| [main_routine.py](main_routine.py) | エントリーポイント（CLI、`--dry-run`、`--case` / `--only`、`--report`、失敗継続、SQLite 記録） |
| [db.py](db.py) | SQLAlchemy ORM（`TestRun` / `CaseResult`）・SQLite WAL 設定・スクリーンショット／ログ保存 |
| [web_api/](web_api/app.py) | FastAPI バックエンド（シナリオ／ケース参照、実行履歴 API、`subprocess.Popen` 実行制御） |
| [web_ui/](web_ui/src/App.tsx) | React + Vite + TypeScript フロントエンド（ケース絞り込み・期待結果表示・実行ボタン・履歴/スクショ閲覧） |
| [executor.py](executor.py) | `helium` / Selenium による操作、`save`、`assert`/`expect` 評価、進捗バッジ表示 |
| [regex_parser.py](regex_parser.py) / [pattern_grammar.lark](pattern_grammar.lark) | `lark` によるパターン文字列のパーサーと文法定義 |
| [convert.py](convert.py) | 統合変換 CLI（`-f md/tsv/mermaid/dot/all`、拡張子自動判定） |
| [yml_md_converter.py](yml_md_converter.py) / [yml_tsv_converter.py](yml_tsv_converter.py) / [yml_mermaid_converter.py](yml_mermaid_converter.py) / [yml_dot_converter.py](yml_dot_converter.py) | Markdown・TSV・Mermaid・Graphviz DOT 変換モジュール |
| [v2_demo.yml](v2_demo.yml) / [redmine_ops_scenario.yml](redmine_ops_scenario.yml) / [frameworkmst_test.yml](frameworkmst_test.yml) / [sample.yml](sample.yml) | サンプル・E2E テストシナリオ YAML |
| [v2_pipeline_test.py](v2_pipeline_test.py) / [web_api_test.py](web_api_test.py) | コアパイプライン・コンバータ・Web API・テストランナーの単体テスト |
| [requirements.txt](requirements.txt) / [SPECIFICATION.md](SPECIFICATION.md) / [SPECIFICATION_V2.md](SPECIFICATION_V2.md) | 依存関係一覧・現行仕様書・次期設計仕様書 |
