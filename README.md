# E2E Pattern Make

**YAML に「手順の部品」と「パターン」を書くだけで、E2E テストケースの全組み合わせを自動で展開・実行する Python ツールです。**

| シナリオの構成図 | ケース間のフロー差分 |
| :---: | :---: |
| ![シナリオの構成図](docs/scenario.png) | ![ケース間のフロー差分](docs/case_diff.png) |

<sub>Web UI の画面例。展開されたケースの構成を図で確認し、ケース同士のフローの違いを比較できます。</sub>

「起票フローが 2 種類 × ステータスが 2 種類 × 更新あり／なし」のようなテストを、**シナリオをコピペせずに** 1 つの YAML で書けます。展開されたケース一覧は、ブラウザを起動する前に表や図で確認できます。

---

## こんな悩みはありませんか？

- 入力値違い・分岐違いのテストを増やすたびに、シナリオを複製して編集している
- 手順を 1 か所直したら、複製した全シナリオを直す羽目になった
- 「条件 A のときは結果 X」という期待結果を、ケースごとに書き分けるのが大変

E2E Pattern Make は、**書くのはパターンだけ。ケース一覧は自動で生成** という形でこれを解決します。

## 特徴

- **操作の流れを関数にまとめることができる**
  クリックや入力など並べた操作に名前を付けて、ひとつの関数（`Functions`）として定義し、呼び出せます。ログインのように何度も使う手順を、毎回書く必要はありません。手順を修正するときも、関数の 1 か所を直すだけで、呼び出しているすべてのケースに反映されます。
- **パターンを書けば、ケースは自動で増える**
  正規表現風の記法を使って、ケースを生成することができます。関数名を使って、`(functionA|functionB)` のように「どちらかを実行する」 や `functionC{0,1}` のように、「1回実行する、または実行しない」といったことを表現したり、配列指定（`Status: ["新規", "進行中"]`）で、入力する内容を「新規」にするケースと「進行中」にするケースを生成できます。さらに、これらのパターンを全組み合わせにしてテストケースを一括展開します。
- **期待結果を「どのケースに何を検証するか」まで宣言できる**
  手順（`click:` / `fill:` / `select:` など）と期待結果（`Expectations`）を分けて書き、`when:` で条件に一致したケースにだけ検証を自動で割り当てます。コードを書かずに、読みやすいシナリオを作れます。
- **実行前に全ケースを確認できる**
  `--dry-run` で、ブラウザを起動せずに展開結果・ステップ数・検証数を確認できます。「想定より組み合わせが多い／少ない」に実行前に気づけます。
- **人が見て分かる形で確認・共有できる**
  Web UI でケース一覧の絞り込み、フロー差分の比較、構成図、実行履歴を見られます。Markdown / TSV / Mermaid / Graphviz DOT への変換で、そのままテスト設計書としてレビューにも使えます。

---

## 書き方を 5 ステップで

YAML は、次のように記載します。ステップ 1〜3 が「最小サンプル 1」、そこにステップ 4〜5 を足したものが「最小サンプル 2」です。題材は、Redmine のデモサイトでのチケット登録〜更新です。

### 最小サンプル 1：手順を書いて、配列で展開する

1. **`Main` に手順を並べる。** `click:` / `fill:` / `select:` / `wait:` を上から書くだけで、ブラウザ操作の流れになります。
2. **繰り返し使う手順は `Functions` に切り出し、`call:` で呼ぶ。** ログインのような共通手順を 1 か所にまとめられ、直すときも 1 か所で済みます。
3. **`loop` の中に値を配列で書くと、要素ごとにケースが展開される。** 同じ手順を、コピペなしで値違いの複数ケースにできます。

> [!NOTE]
> ファイルの先頭には `Functions` を置きますが、書くときは `Main` から始めて、あとから部品に切り出していく流れで構いません。

```yaml
URL: "https://my.redmine.jp/demo/"

Functions:                      # ステップ2：繰り返し使う手順に名前を付ける
  - name: "login"
    main:
      - click: ログイン
      - fill: { ログインID: manager, パスワード: manager }
      - click: ログイン

Main:                           # ステップ1：手順を上から並べる
  - call: login                 # ステップ2：部品を呼び出す
  - click: Projects
  - click: デモ用プロジェクト
  - label: issue_triage_loop    # ステップ3：loop の中の配列が展開される
    loop:
      - click: Issues
      - click: New issue
      - wait: Create            # 画面に「Create」が出るまで待つ
      - fill: { Subject: "テスト起票" }
      - select: { Status: ["新規", "進行中"], label: status }   # 2通り → 2ケース
      - click: Create
      - wait: 2                 # 2秒待つ
```

`Status` の配列が 2 要素なので、**2 ケース** に展開されます。

| # | このケースでやること（ログイン処理とデモ用プロジェクトを選ぶのは共通） |
| :---: | :--- |
| 1 | Issuesタブをクリックして、ステータス「**新規**」のチケットを起票する |
| 2 | Issuesタブをクリックして、ステータス「**進行中**」のチケットを起票する |

配列を 2 つ以上書くと、その全組み合わせ（直積）に展開されます。

### 最小サンプル 2：パターンで「選ぶ・回数を変える」、期待結果をケースごとに

最小サンプル 1 に、次の 2 つを足します。

4. **`Patterns` で、手順の選び方を書く。** `(a|b)` で「どちらかを選ぶ」、`a{0,1}` で「0 回か 1 回実行する」のように、正規表現に近い書き方で手順の組み合わせを表せます（記法の一覧は [`Patterns` で使える記法](#patterns-で使える記法) を参照）。`Main` からは `call: { pattern: ..., label: ... }` で呼びます。
5. **`Expectations` で、期待結果を手順から切り離して書く。** `checkpoint:` で検証を入れる位置に印を付け、`at:` でその位置を指定します。`when:` を付けると、条件に一致するケースにだけ検証が適用されます。

> [!NOTE]
> 説明用に簡略化しています（件名を固定の文字にするなど）。実際に動かす完成形は [v2_demo.yml](v2_demo.yml) です。

```yaml
URL: "https://my.redmine.jp/demo/"

Functions:
  - name: "login"
    main:
      - click: ログイン
      - fill: { ログインID: manager, パスワード: manager }
      - click: ログイン

  - name: "bug_triage"          # ステップ4：バグとして起票する部品
    main:
      - select: { Tracker: バグ }
      - wait: 1
      - select: { Priority: 急いで }

  - name: "feature_triage"      # ステップ4：機能要望として起票する部品
    main:
      - select: { Tracker: 機能 }
      - wait: 1
      - select: { Priority: 通常 }

  - name: "follow_up"           # ステップ4：作成後に進捗率を 10% に更新する部品
    main:
      - click: Edit
      - wait: 1
      - select: { "% Done": "10 %" }
      - click: Submit

Patterns:                       # ステップ4：部品の選び方を書く
  - name: "ticket_flow"
    pattern: "(bug_triage|feature_triage)"   # どちらかを選ぶ → 2通り
  - name: "optional_follow_up"
    pattern: "follow_up{0,1}"                # 0回 or 1回（スキップ or 実行）→ 2通り

Main:
  - call: login
  - click: Projects
  - click: デモ用プロジェクト
  - label: issue_triage_loop
    loop:
      - click: Issues
      - click: New issue
      - wait: Create
      - call: { pattern: ticket_flow, label: flow }              # ステップ4：パターンを呼ぶ
      - fill: { Subject: "テスト起票" }
      - select: { Status: ["新規", "進行中"], label: status }    # 2通り（最小サンプル1と同じ）
      - click: Create
      - wait: 2
      - save: { var: issue_id, from: url, regex: "/issues/(\\d+)" }   # 作成されたチケット番号を保存
      - checkpoint: after_create                                 # ステップ5：検証を入れる位置
      - call: { pattern: optional_follow_up, label: followup }   # ステップ4：パターンを呼ぶ
      - checkpoint: after_followup                               # ステップ5：検証を入れる位置

Expectations:                   # ステップ5：どの位置で、どの条件のケースに、何を検証するか
  - at: after_create                         # 全ケース共通の検証
    url: "/issues/${issue_id}"
    text: "created."
    not_text: "error"

  - at: after_create                         # 条件付き検証（バグ & 進行中のケースだけ）
    when: { flow: bug_triage, status: 進行中 }
    fields: { Status: "進行中", Priority: "急いで" }

  - at: after_create                         # 条件付き検証（機能要望のケースだけ）
    when: { flow: feature_triage, status: ["新規", "進行中"] }
    fields: { Priority: "通常" }

  - at: after_followup                       # 条件付き検証（follow_up を実行したケースだけ）
    when: { followup: follow_up }
    text: "Successful update."
    fields: { "% Done": ["10%", "10 %"] }
```

「起票フロー（2 通り）× ステータス（2 通り）× 更新の有無（2 通り）」が掛け合わさり、**全 8 ケース** が自動で生成されます。各ケースの `checkpoint` 位置には、`when:` に一致する期待結果だけが差し込まれます。

```mermaid
flowchart LR
    S(["ログイン → New issue"]) --> F{"ticket_flow<br/>bug_triage / feature_triage<br/>2通り"}
    F --> ST{"Status<br/>新規 / 進行中<br/>2通り"}
    ST --> FU{"optional_follow_up<br/>スキップ / 実行<br/>2通り"}
    FU --> R(["2 × 2 × 2 = 8 ケース"])
```

**すべてのケースで確認されること（共通）**: チケットが作成されている（URL が `/issues/<番号>` になり、「created.」が表示され、「error」が出ていない）。

生成される 8 ケースは次のとおりです（**太字** がケースごとに変わる部分です）。

| # | このケースでやること | 共通に加えて確認されること |
| :---: | :--- | :--- |
| 1 | **バグ**を、ステータス「**新規**」で起票する（優先度: 急いで）。起票後の更新は**しない** | （共通のみ） |
| 2 | **バグ**を、ステータス「**進行中**」で起票する（優先度: 急いで）。起票後の更新は**しない** | ステータスが「進行中」、優先度が「急いで」 |
| 3 | **バグ**を、ステータス「**新規**」で起票し、**続けて進捗率を 10% に更新する** | 更新成功のメッセージ（`Successful update.`）、進捗率が 10% |
| 4 | **バグ**を、ステータス「**進行中**」で起票し、**続けて進捗率を 10% に更新する** | ステータスが「進行中」、優先度が「急いで」、更新成功のメッセージ、進捗率が 10% |
| 5 | **機能要望**を、ステータス「**新規**」で起票する（優先度: 通常）。起票後の更新は**しない** | 優先度が「通常」 |
| 6 | **機能要望**を、ステータス「**進行中**」で起票する（優先度: 通常）。起票後の更新は**しない** | 優先度が「通常」 |
| 7 | **機能要望**を、ステータス「**新規**」で起票し、**続けて進捗率を 10% に更新する** | 優先度が「通常」、更新成功のメッセージ、進捗率が 10% |
| 8 | **機能要望**を、ステータス「**進行中**」で起票し、**続けて進捗率を 10% に更新する** | 優先度が「通常」、更新成功のメッセージ、進捗率が 10% |

`flow` / `status` / `followup` は、YAML の `label:` で付けた名前です。`when:` での条件指定、`--only flow=bug_triage` のような絞り込み、次の `--dry-run` の出力で使われます。

`--dry-run` なら、ブラウザを起動せずに次の展開結果をすぐ確認できます（[v2_demo.yml](v2_demo.yml) での実行例）。

```text
URL: https://my.redmine.jp/demo/
Setup steps: 6
Total cases: 8
Teardown steps: 0
  [1] flow=bug_triage,followup=(スキップ),status=新規 (steps=13, asserts=1)
  [2] flow=bug_triage,followup=(スキップ),status=進行中 (steps=14, asserts=2)
  [3] flow=bug_triage,followup=follow_up,status=新規 (steps=18, asserts=2)
  [4] flow=bug_triage,followup=follow_up,status=進行中 (steps=19, asserts=3)
  [5] flow=feature_triage,followup=(スキップ),status=新規 (steps=14, asserts=2)
  [6] flow=feature_triage,followup=(スキップ),status=進行中 (steps=14, asserts=2)
  [7] flow=feature_triage,followup=follow_up,status=新規 (steps=19, asserts=3)
  [8] flow=feature_triage,followup=follow_up,status=進行中 (steps=19, asserts=3)
```

同じ展開結果をもとに、**ブラウザでの自動実行**・**Web UI での確認／絞り込み実行**・**Markdown / TSV / Mermaid 出力** のすべてが一貫して動作します。

---

## クイックスタート

### 1. インストール

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### 2. まずは展開結果だけ確認する（Chrome 不要）

```powershell
.\.venv\Scripts\python.exe main_routine.py v2_demo.yml --dry-run
```

上の「30 秒でわかる例」と同じ 8 ケースの一覧が表示されます。

### 3. ブラウザで実際に実行する

```powershell
.\.venv\Scripts\python.exe main_routine.py v2_demo.yml
```

> [!NOTE]
> ブラウザ実行には Google Chrome が必要です（操作には `helium` を使用します）。
> `v2_demo.yml` は公開の Redmine デモサイトに対して、チケットを作成・更新します。

実行中は、画面左下に現在のパターン番号を示すバッジが表示されます。

---

## 使い方

### Web UI（FastAPI + SQLite + React）

展開されたテストケース一覧（パラメータ絞り込み・`Expectations`・Mermaid 図）、実行履歴、**画面からのテスト実行／中止** もできます。

Web UI（React + Vite + TypeScript）を使うには、最初に一度ビルドします（要 Node.js LTS）：

```powershell
cd web_ui
npm install
npm run build
cd ..
```

#### パターンA：ビルド済み UI を FastAPI 1 サーバーで配信する（通常利用）

```powershell
.\.venv\Scripts\python.exe -m uvicorn web_api.app:app --reload --port 8000
```

ブラウザで `http://127.0.0.1:8000` を開きます。

#### パターンB：React 開発サーバー（Vite HMR）＋ FastAPI を併用する（UI を開発する場合）

ターミナル 1（バックエンド API）：

```powershell
.\.venv\Scripts\python.exe -m uvicorn web_api.app:app --reload --port 8000
```

ターミナル 2（フロントエンド開発サーバー、`/api` と `/artifacts` を 8000 番へプロキシ）：

```powershell
cd web_ui
npm run dev
```

ブラウザで `http://localhost:5173` を開きます。

### シナリオをドキュメント・表・図に変換する

統合コマンド [convert.py](convert.py) で、Markdown / TSV / Mermaid / Graphviz DOT を生成できます。レビュー用のテスト設計書として、そのまま共有できます。

```powershell
# 形式を指定して出力 (-f md / tsv / mermaid / dot)
.\.venv\Scripts\python.exe convert.py v2_demo.yml -f md -o v2_demo.md

# 出力ファイルの拡張子 (.md / .tsv / .mmd / .dot) から形式を自動判定（-f 省略可）
.\.venv\Scripts\python.exe convert.py v2_demo.yml -o v2_demo.mmd

# 全4形式（.md / .tsv / .mmd / .dot）を一括出力
.\.venv\Scripts\python.exe convert.py v2_demo.yml -f all
```

### 単体テストを実行する

```powershell
.\.venv\Scripts\python.exe v2_pipeline_test.py
.\.venv\Scripts\python.exe web_api_test.py
```

---

## 現時点の制約

- 実行ブラウザは Google Chrome です（`helium` / Selenium を使用）。
- 全組み合わせ（直積）を展開するため、因子を増やすとケース数が急増します。
- 上限のない繰り返し（`*`, `+`, `{1,}` など）はパターンに使えません。

---

## YAML の書き方

トップレベルに `URL`（任意）、`Functions`（任意）、`Patterns`（任意）、`Main`（必須）、`Expectations`（任意）を記述します。実際の書き方は、上の「書き方を 5 ステップで」を参照してください。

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
| `expect` / `assert` | `url` / `text` / `not_text` / `fields` を検証（手順の途中に直接書くことも、`Expectations` にまとめて書くこともできます） |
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

---

## 主なファイル構成

<details>
<summary>ファイル一覧を見る</summary>

| ファイル | 役割 |
| :--- | :--- |
| [model.py](model.py) / [loader.py](loader.py) / [expander.py](expander.py) | YAML 読込・正規化・静的検証・`TestCase` 一括展開のコアパイプライン |
| [operation_definition.py](operation_definition.py) / [operation_elements.py](operation_elements.py) | 操作のキー名と値の検証ルール、操作・関数・パターンのデータモデル（キー名の別名の解決を含む） |
| [pattern_table.py](pattern_table.py) | 複数の配列から、全組み合わせ（直積）の表を作るユーティリティ |
| [main_routine.py](main_routine.py) | エントリーポイント（CLI、`--dry-run`、`--case` / `--only`、`--report`、失敗継続、SQLite 記録） |
| [db.py](db.py) | SQLAlchemy ORM（`TestRun` / `CaseResult`）・SQLite WAL 設定・スクリーンショット／ログ保存 |
| [web_api/](web_api/app.py) | FastAPI バックエンド（シナリオ／ケース参照、実行履歴 API、`subprocess.Popen` 実行制御） |
| [web_ui/](web_ui/src/App.tsx) | React + Vite + TypeScript フロントエンド（ケース絞り込み・期待結果表示・実行ボタン・履歴/スクショ閲覧） |
| [executor.py](executor.py) | `helium` / Selenium による操作、`save`、`assert`/`expect` 評価、進捗バッジ表示 |
| [regex_parser.py](regex_parser.py) / [pattern_grammar.lark](pattern_grammar.lark) | `lark` によるパターン文字列のパーサーと文法定義 |
| [convert.py](convert.py) | 統合変換 CLI（`-f md/tsv/mermaid/dot/all`、拡張子自動判定） |
| [yml_md_converter.py](yml_md_converter.py) / [yml_tsv_converter.py](yml_tsv_converter.py) / [yml_mermaid_converter.py](yml_mermaid_converter.py) / [yml_dot_converter.py](yml_dot_converter.py) | Markdown・TSV・Mermaid・Graphviz DOT 変換モジュール |
| [v2_demo.yml](v2_demo.yml) / [redmine_ops_scenario.yml](redmine_ops_scenario.yml) / [redmine_full_demo.yml](redmine_full_demo.yml) | サンプル・E2E テストシナリオ YAML |
| [v2_pipeline_test.py](v2_pipeline_test.py) / [web_api_test.py](web_api_test.py) | コアパイプライン・コンバータ・Web API・テストランナーの単体テスト |
| [requirements.txt](requirements.txt) / [SPECIFICATION.md](SPECIFICATION.md) / [SPECIFICATION_V2.md](SPECIFICATION_V2.md) | 依存関係一覧・仕様書 |

</details>
