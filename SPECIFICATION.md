# プログラム仕様書 (`browser_operation`)

## 1. 概要

本プログラムは、YAML 形式で記述したブラウザ操作手順および正規表現風のパターン定義を解析し、取り得る操作の組み合わせ（直積）を一括展開して Chrome ブラウザ上で順次実行・検証する自動操作・E2E テストツールです。

あわせて、展開済みのテストケース一覧（`list[TestCase]`）を単一ソースとして利用し、人間がレビューしやすい形式（Markdown / TSV / Mermaid / Graphviz DOT）へ変換・可視化するコンバータ群を備えています。

---

## 2. システム構成とデータフロー

```text
[YAML ファイル]
      │
      ▼
[1. loader.py + model.py]  YAML読込・正規化（動詞キー/従来記法吸収）・静的バリデーション
      │                    └─ Scenario (url, functions, patterns, setup, main_items, teardown)
      ▼
[2. expander.py]           regex_parser.py (Lark) + 直積展開 → ExpandedPlan (list[TestCase])
      │                    （LABEL/when 解決・検証ゼロ警告・展開数上限チェック）
      ├──► [--dry-run]     ケース一覧・件数・警告のみ出力して終了
      ├──► [コンバータ]     convert.py（統合CLI: md / tsv / mermaid / dot / all）
      │                      ├─ yml_md_converter.py / yml_tsv_converter.py（期待結果列付き表）
      │                      └─ yml_mermaid_converter.py / yml_dot_converter.py
      └──► [3. main_routine.py + executor.py]
                           Helium / Selenium による Chrome 操作・変数置換・assert評価・バッジ表示
```

> [!NOTE]
> 旧 [__ast.py](__ast.py) および [runtime.py](runtime.py) は、既存の単体テスト（`ast_test.py` 等）との互換性維持のため残置していますが、現行の `main_routine.py`、`yml_md_converter.py`、`yml_tsv_converter.py` はすべて `loader.py` + `expander.py` の一元化パイプラインを使用しています。

---

## 3. YAML シナリオ仕様

### 3.1. トップレベル構造

| セクション | 必須 | 状態 | 説明 |
| :--- | :---: | :---: | :--- |
| `URL` | 任意 | 実装済 | 起動時に開く URL を指定する（未指定時は `https://my.redmine.jp/demo/`） |
| `Setup` | 任意 | 実装済 | ループ実行前に行う前処理ステップのリスト（`Main` 内の最初の `loop` より前の手順も `Setup` の後ろに連結して前処理として実行） |
| `Teardown` | 任意 | 実装済 | 全ケース完了後に行う後片付けステップのリスト（`Main` 内の最後の `loop` より後の手順も `Teardown` の前に連結して実行） |
| `Functions` | 任意 | 実装済 | 再利用可能な操作ブロック（サブルーチン）のリストを定義する |
| `Patterns` | 任意 | 実装済 | `Functions` を正規表現風の記法で組み合わせたパターン定義する |
| `Main` | 必須 | 実装済 | 実行するメインの操作手順および `loop` 定義を記述する |
| `Expectations` | 任意 | 実装済 | `at:`（`checkpoint` 名）および `when:` 条件に基づく期待結果ルールを操作手順から分離して定義する |

### 3.2. 操作記法とキー仕様（動詞キー記法 / 従来記法）

[loader.py](loader.py) により、直感的な**動詞キー記法**と従来の **`A` / `O` / `VAL` 記法**の両方を同一の `Step`（[model.py](model.py)）へ正規化します。

| 動詞キー（推奨） | 従来キー（互換維持） | 状態 | 説明 |
| :--- | :--- | :---: | :--- |
| `click` / `dblclick` | `A: click` / `dblclick` + `O:` | 実装済 | 対象文字列・`title` 属性・送信ボタンをクリック（配列時は `loop` 内で反復展開） |
| `fill` | `A: input` + `O:` + `VAL:` | 実装済 | 入力欄へテキスト入力（`fill` は辞書で複数項目をまとめて記述可。単一項目のみ `label:` 指定可） |
| `select` | `A: select` + `O:` + `VAL:` | 実装済 | セレクトボックスの選択肢を選択（配列時は `loop` 内で反復展開） |
| `wait` | `A: wait` + `O:` / `SEC:` | 実装済 | 整数指定時は秒数待機、文字列指定時は対象テキスト出現待機（最大 30 秒） |
| `call` | `A: call` + `FUNC:` / `P:` | 実装済 | `Function` または `Pattern` の呼び出し（文字列指定時は `Functions` / `Patterns` から自動判別） |
| `expect` / `assert` | `assert:` | 実装済 | 期待結果の検証（インライン記述・`when:` 条件付き対応） |
| `checkpoint` | - | 実装済 | 手順上に評価地点の目印を置き、`Expectations` の `at:` から参照可能にする |
| `save` | - | 実装済 | URL・項目値・CSS 要素から値を取得してケース内変数へ保存 |
| `label` | `LABEL:` | 実装済 | 配列項目・`Pattern` 呼び出し・`loop` ブロックの識別ハンドル |
| - | `S` / `PRED` / `SEL` / `TO` / `T` | 未使用 | 予約キー（実行系では未使用） |
| - | `I` (`iteratable`) | 内部利用 | 旧実装との互換用フラグ |
| - | `drag` / `rclick` / `upload` | 未実装 | `operation_definition.py` に定義のみ存在（実行系未実装） |

### 3.3. アクション実行仕様（[executor.py](executor.py)）

| `action` 値 | 動作 |
| :--- | :--- |
| `click` / `dblclick` | 1) 表示中の `input[type='submit'][value='...']` があれば中央スクロールして直接クリック。<br>2) 表示中の `[title='...']` 要素があれば縦横中央スクロール（`inline: 'center', block: 'center'`）して直接クリック。<br>3) 上記に一致しなければ `helium.click(target)` を実行し、失敗時は `[title='...']` 再確認 → `wait_until`（最大 20 秒）→ リトライを行う。 |
| `input` | `helium.write(values, into=objects)` を実行 |
| `select` | `helium.select(objects, values)` を実行 |
| `wait` | `second > 0` の場合は `time.sleep(second)`。それ以外で `objects != ""` の場合は `wait_until(Text(objects).exists, timeout_secs=30)` |
| `save` | `save_spec` に従い値を取得し、任意で `regex` 抽出してケース変数辞書へ保存（詳細は 3.6 参照） |
| `assert` | `assert_spec` に基づき期待結果を検証（詳細は 3.5 参照） |
| `call` | `expander.py` による展開時に `Function` または `Pattern` 展開結果へ置き換えられる |

### 3.4. `checkpoint`・`Expectations`・`LABEL` と `when:`（実装済）

操作手順（`Main`）をすっきり保つため、手順側には `- checkpoint: <名前>` を置き、期待結果はトップレベルの `Expectations:` に分離して記述できます（従来のインライン `expect:` / `assert:` も引き続き併用可能です）。

```yaml
Main:
  - label: issue_triage_loop
    loop:
      - call: { pattern: ticket_flow, label: flow }
      - select:
          Status: ["新規", "進行中"]
          label: status
      - click: Create
      - checkpoint: after_create

Expectations:
  - at: after_create
    url: "/issues/"
    not_text: "error"

  - at: after_create
    when:
      flow: bug_triage
      status: 進行中
    fields:
      Status: "進行中"
      Priority: "急いで"
```

- **`checkpoint:` と `at:` の解決**：
  - `expander.py` が展開時に `checkpoint: <名前>` の位置へ `at: <名前>` に一致する `Expectations` ルールを差し込みます（`at:` を省略したルールは `loop` または単一ケースの末尾で評価）。
  - `Expectations` の `at:` に存在しない `checkpoint` 名を指定した場合は、`loader.py` の静的検証で `ValueError` を送出します。
- **`LABEL` の付与**：
  - `loop` 内の配列操作（`target` または `value` が 2 要素以上）、`Pattern` 呼び出し（`call` + `pattern`）、および `loop` ブロック自体に `label:`（または `LABEL:`）を付与できます。
- **静的バリデーション（[loader.py](loader.py) / [expander.py](expander.py)）**：
  - 未定義の `Function` / `Pattern` 呼び出し、`Functions` の循環参照（DFS 検出）、同一 `loop` 内の `LABEL` 重複、予約語（`called`, `default`）の `LABEL` 使用時は `ValueError` を送出します。
  - インライン `expect:` および `Expectations` 内の `when:` に存在しない `LABEL` 名や展開候補にない値が指定されている場合は、`expand()` 実行時に `ValueError` を送出します。
- **`when:` の照合ルール**：
  - `when:` 内のキーはすべて **AND 条件**、各キーの値がリストの場合は **OR（いずれかに一致）** として展開時に照合します。
  - 複数のルール／`expect:` が一致した場合は、記述順にすべて実行します。
  - 期待結果定義が 1 つ以上存在するにもかかわらず、あるケースで一致する期待結果が 0 件になった場合は `ExpandedPlan.warnings` に警告を記録します。

### 3.5. `expect:` / `assert:` ブロック仕様

| キー | 型 | 複数指定時の規則 | 判定内容 |
| :--- | :--- | :---: | :--- |
| `url` | `str` / `list[str]` | **AND**（すべて含む） | `driver.current_url` に指定文字列が含まれること |
| `text` | `str` / `list[str]` | **AND**（すべて含む） | `body.text`（ページ全体の表示テキスト）に指定文字列が含まれること |
| `not_text` | `str` / `list[str]` | **AND**（いずれも含まない） | `body.text` に指定文字列が含まれないこと |
| `fields` | `dict[str, str \| list[str]]` | **OR**（値のリストはどれか 1 つに一致） | ラベル名に対応するフォーム項目（`<label for>` 配下の `input`/`select`/`textarea`）、`.attribute`（`.label` + `.value`）、またはテーブル（`th` + `td`）の値が期待値と一致（または部分一致）すること |

いずれかの条件を満たさない場合は `AssertionError` を送出します。

### 3.6. 変数と `save:` 仕様（実装済）

ステップ内の `objects`、`values`、`assert_spec` に `${変数名}` を記述すると、実行時に解決されます（未定義の `${...}` はそのまま残ります）。

- **組み込み変数**：
  - `${case_id}`：パラメータから決定的に生成されたケース ID（例：`flow=bug_triage,status=進行中`。`loop` なし時は `default`）
  - `${case_index}`：1 始まりのケース連番（`Setup` は `0`）
  - `${timestamp}`：実行開始時刻（`YYYYMMDD_HHMMSS`）
- **動的変数保存（`save:`）**：
  - `save: { var: issue_id, from: url, regex: "/issues/(\\d+)" }`（URL から正規表現で抽出）
  - `save: { var: title, field: Subject }`（ラベルに対応する項目値を取得）
  - `save: { var: heading, css: "h2" }`（CSS セレクタ一致要素のテキストを取得）

### 3.7. `loop`・`Patterns` の仕様

- **総ケース数と上限**：1 つの `loop` の総ケース数は、各 `Pattern` の展開数と（各パターン枝における）配列要素数の積の合計となります。`--max-cases`（デフォルト `1000`）を超える場合は展開前に `ValueError` で停止します。
- **`Patterns` の文法仕様（[pattern_grammar.lark](pattern_grammar.lark)）**：

| 記法 | 文法ルール | 意味 |
| :--- | :--- | :--- |
| 関数名 | `/[a-zA-Z0-9_]{1,30}/` | 呼び出す `Function` 名（英数字・アンダースコアのみ） |
| `A\|B` | `pextended_reg_exp "\|" pere_branch` | `A` または `B` の選択（OR） |
| `A B` | `pere_branch " " pere_expression` | `A` の後に `B` を順序付きで連結（各要素が複数候補を持つ場合は全組み合わせを展開） |
| `A{N}` | `"{" dup_count_max "}"` | `A` をちょうど `N` 回繰り返す（`N >= 1`） |
| `A{min,max}` | `"{" dup_count_min "," dup_count_max "}"` | `A` を `min` 回〜 `max` 回繰り返す（`min >= 0`, `max >= 1`） |
| `( ... )` | `"(" pextended_reg_exp ")"` | グループ化 |

- 有限回の展開を保証するため、上限のない繰り返し（`*`, `+`, `{1,}`）は文法上禁止されています。

### 3.8. 未実装（将来拡張予定・P1 残り / P3）

以下は [SPECIFICATION_V2.md](SPECIFICATION_V2.md) で設計済み・未実装の項目です：
- **Playwright 移行**：要素解決優先順の標準化、strict モード（重複時エラー）、`in:` / `near:` 絞り込み、ARIA スナップショット出力
- **ケース独立化**：ケースごとの `BrowserContext` 分離、`storageState` によるセッション再利用（現状は失敗後にベース URL へ戻して同一ブラウザで継続）
- **その他拡張**：`exclude` / `constraints`、`pairwise` モード、YAML 用 JSON Schema、`Function` の日本語表示名（`title:`）、`drag` / `rclick` / `upload`

---

## 4. 実行・変換コマンドおよび Web UI

### 4.1. ブラウザ自動操作・テストランナー（[main_routine.py](main_routine.py)）

```powershell
.\.venv\Scripts\python.exe main_routine.py <YAMLファイル> [--dry-run] [--max-cases 1000] [--case <ID/番号>] [--only <label=value>] [--report <path.json>] [--run-id <ID>] [--no-db] [--db-url <URL>] [--wait-after 0]
```

- `--dry-run` 指定時はブラウザを起動せず、URL・`Setup`/`Teardown` ステップ数・総ケース数・警告・各 `TestCase` の ID / ステップ数 / アサート数を表示して終了コード `0` で終了します。
- `--case`（ケース連番または `case_id` 指定、複数指定／カンマ区切り可）および `--only label=value`（パラメータ一致絞り込み）で実行対象を限定できます。
- 通常実行時は `helium.start_chrome(...)` で Chrome を起動し、`Setup` → 各 `TestCase` → `Teardown` の順に実行します。実行中は画面左下（`bottom: 16px; left: 16px; pointer-events: none;`）に `パターン X / Y | action target` のフローティングバッジを表示します。
- **失敗時継続・スクリーンショット・終了コード**：あるケースで例外または `AssertionError` が発生しても後続ケースを継続し、`artifacts/run_<id>/case_<index>_fail.png` へスクリーンショットを保存してベース URL へ復帰します。全件 PASS 時のみ終了コード `0`、失敗／エラー時は `1` を返します。
- **履歴保存・JSON レポート**：`--no-db` を付けない限り [db.py](db.py) 経由で SQLite（`runs.db`、環境変数 `DATABASE_URL` で差し替え可）に `TestRun` / `CaseResult` を逐次記録します。`--report <path.json>` 指定時はケース単位の結果 JSON を書き出します。

### 4.2. Web UI・API サーバー（[web_api/](web_api/app.py) / [web_ui/](web_ui/src/App.tsx)）

FastAPI + SQLAlchemy（SQLite WAL モード） + React（Vite + TypeScript）で構成されるダッシュボードを提供します。

```powershell
.\.venv\Scripts\python.exe -m uvicorn web_api.app:app --reload --port 8000
```

- **主要エンドポイント**：
  - `GET /api/health`：サーバー状態・DB 種別・現在実行中の `active_run_id` を返却
  - `GET /api/scenarios` / `GET /api/scenarios/{name}`：ワークスペース直下の `.yml` シナリオ一覧・展開ケース・因子メタデータ・`Expectations`・Mermaid フロー図を返却（トラバーサル防止あり）
  - `GET /api/runs` / `GET /api/runs/{run_id}`：実行履歴・ケース別結果・失敗スクリーンショット URL（`/artifacts/...`）・実行ログ末尾を返却
  - `POST /api/runs`：`TestRun`（`status="running"`）を作成し、`web_api/runner_manager.py` が `subprocess.Popen`（`shell=False`）で `main_routine.py --run-id <id>` を起動（同時実行は 1 件までに排他制御し、競合時は HTTP `409`）
  - `POST /api/runs/{run_id}/cancel` / `POST /api/runs/import` / `DELETE /api/runs/{run_id}`：実行中止・外部 JSON インポート・履歴削除
- ビルド済みの `web_ui/dist/` が存在する場合は FastAPI が `/` から SPA を直接配信します（開発時は `web_ui/` で `npm run dev` を実行し、`http://localhost:5173` からプロキシ利用可）。

### 4.3. ドキュメント・可視化出力コンバータ

統合 CLI [convert.py](convert.py) により 4 形式すべてを出力できます（各モジュール単体実行も互換維持）。

```powershell
# 形式指定 / 拡張子自動判定 / 全形式一括出力
.\.venv\Scripts\python.exe convert.py v2_demo.yml -f md -o v2_demo.md
.\.venv\Scripts\python.exe convert.py v2_demo.yml -o v2_demo.mmd
.\.venv\Scripts\python.exe convert.py v2_demo.yml -f all
```

| スクリプト / `-f` | 個別コマンド例 | 出力内容 |
| :--- | :--- | :--- |
| `yml_md_converter.py` (`md`) | `.\.venv\Scripts\python.exe yml_md_converter.py v2_demo.yml v2_demo.md` | `expander.expand` の `TestCase` 一覧を用いた操作手順、`loop` ごとの**`期待結果` 列付き組み合わせ表**、テキストツリー（`{0,1}` は「〜する？ → しない(スキップ) / する」表記）、Mermaid 横向きツリー（`graph LR`）、検証警告 |
| `yml_tsv_converter.py` (`tsv`) | `.\.venv\Scripts\python.exe yml_tsv_converter.py v2_demo.yml v2_demo.tsv` | 定型手順＋**`期待結果` 列付き組み合わせ表**の TSV |
| `yml_mermaid_converter.py` (`mermaid`/`mmd`) | `.\.venv\Scripts\python.exe yml_mermaid_converter.py v2_demo.yml v2_demo.mmd` | Mermaid フローチャート（`flowchart TD`、`loader.py` 経由で新旧記法対応） |
| `yml_dot_converter.py` (`dot`) | `.\.venv\Scripts\python.exe yml_dot_converter.py v2_demo.yml v2_demo.dot` | Graphviz DOT 形式の有向グラフ（`loader.py` 経由で新旧記法対応） |

---

## 5. ファイル一覧

### 現行稼働ファイル
- [model.py](model.py) / [loader.py](loader.py) / [expander.py](expander.py)
- [main_routine.py](main_routine.py) / [executor.py](executor.py) / [db.py](db.py)
- [web_api/](web_api/app.py) (`__init__.py`, `schemas.py`, `runner_manager.py`, `app.py`)
- [web_ui/](web_ui/src/App.tsx) (`package.json`, `vite.config.ts`, `src/...`)
- [operation_definition.py](operation_definition.py) / [operation_elements.py](operation_elements.py)
- [regex_parser.py](regex_parser.py) / [pattern_grammar.lark](pattern_grammar.lark) / [pattern_table.py](pattern_table.py)
- [convert.py](convert.py) / [yml_md_converter.py](yml_md_converter.py) / [yml_tsv_converter.py](yml_tsv_converter.py) / [yml_mermaid_converter.py](yml_mermaid_converter.py) / [yml_dot_converter.py](yml_dot_converter.py)
- [requirements.txt](requirements.txt)

### サンプル・テストシナリオ・ドキュメント
- [sample.yml](sample.yml) / [demo_features.yml](demo_features.yml) / [redmine_full_demo.yml](redmine_full_demo.yml) / [redmine_ops_scenario.yml](redmine_ops_scenario.yml) / [frameworkmst_test.yml](frameworkmst_test.yml) / [v2_demo.yml](v2_demo.yml) / [operation.yml](operation.yml)
- [demo_features.md](demo_features.md) / [redmine_full_demo.md](redmine_full_demo.md) / [redmine_ops_scenario.md](redmine_ops_scenario.md) / [frameworkmst_test.md](frameworkmst_test.md) / [v2_demo.md](v2_demo.md) / [v2_demo.tsv](v2_demo.tsv)
- [README.md](README.md) / [SPECIFICATION.md](SPECIFICATION.md) / [SPECIFICATION_V2.md](SPECIFICATION_V2.md)

### テスト・旧版・メモ
- テスト：`v2_pipeline_test.py`（現行パイプラインの単体テスト）、`web_api_test.py`（FastAPI / DB / ランナーの単体テスト）、`ast_test.py`, `operation_elements_test.py`, `regex_parser_test.py`, `ast_test_result`
- 旧実装・レガシー：`__ast.py`, `runtime.py`, `old_ast.py`（旧 `ast.py`）, `exec_tree.py`, `function.py`, `loop.py`, `tree_element.py`, `yml_operation.py`, `backup`
- メモ・参考資料：`やること`, `regexp_grammar`, `sample.yaml`, `sample.tsv`, `samplepage.html`
