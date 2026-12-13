# プログラム仕様書 v2（設計・改訂仕様）

> [!NOTE]
> 本ドキュメントは、現行仕様（[SPECIFICATION.md](SPECIFICATION.md)）を発展させ、**「ケース一覧の事前展開」「ケース独立実行」「Playwright 移行」「`LABEL` / `when` 統一」「動詞キー記法」** を組み込んだ v2 の設計仕様書です。

---

## 1. 概要と改訂方針

本プログラムは、YAML で記述したブラウザ操作手順および正規表現風のパターン定義から実行パターンの組み合わせを自動展開し、Web ブラウザ上で実行・検証する E2E テストツールです。

v2 では、人間にとっての読みやすさ・表形式テストケースへの変換しやすさに加え、**AI エージェントとの協働（指示書生成・検証・失敗時の再実行）**を前提に以下の方針で刷新します。

1. **単一ソース化**：YAML から平らなテストケース一覧（`list[TestCase]`）を 1 か所で生成し、実行・`--dry-run`・表出力（Markdown / TSV）のすべてで同じ一覧を使う。
2. **ケースの独立性**：ケースごとに独立したブラウザコンテキストで実行し、前ケースの状態を引き継がない。
3. **Playwright 移行**：厳密な要素特定（重複時エラー）と自動待機を標準化する。
4. **書きやすさと期待結果の統一**：動詞キー記法（従来記法も互換維持）と、`LABEL` 1 種類に統一した `when:` 条件付き検証を提供する。

---

## 2. システム構成とデータフロー

```text
[YAML ファイル]
      │
      ▼
[1. loader.py + model.py]  YAML読込・正規化（新旧記法吸収）・静的バリデーション
      │  └─ Scenario (url, functions, patterns, setup, loops, teardown)
      ▼
[2. expander.py]           regex_parser.py (Lark) + 直積展開 → list[TestCase]
      │                    （when 適用・検証ゼロ検出・展開数上限チェック）
      ├──► [--dry-run]     ケース一覧・件数・静的検証結果のみ出力して終了
      ├──► [コンバータ]     yml_md_converter / yml_tsv_converter / Mermaid / DOT
      │                    （list[TestCase] から期待結果列付きの表を直接生成）
      └──► [3. runner.py + executor.py (Playwright)]
                           ケースごとに BrowserContext 生成 → 実行 → JSON/スクショ出力
```

### 2.1. 主要モジュール構成（v2）

| モジュール | 役割 | 備考 |
| :--- | :--- | :--- |
| `model.py` | `Step`, `LoopBlock`, `Scenario`, `TestCase` の `dataclass` 定義 | 旧 `operation_elements.py` を置換 |
| `loader.py` | YAML 読込、動詞キー／旧 `A`/`O`/`VAL` の正規化、静的検証（循環参照・`LABEL`重複・`when`誤記） | 標準 `ast` との名前衝突を解消 |
| `expander.py` | `Scenario → list[TestCase]` の一括展開 | 旧 `__ast.py` / `runtime.py` を置換 |
| `regex_parser.py` / `pattern_grammar.lark` | 正規表現風パターンのパース | **現行を流用** |
| `runner.py` / `executor.py` | Playwright によるケース独立実行・`assert` 評価・JSON レポート出力 | Helium / Selenium から移行 |

### 2.2. `TestCase` のデータ構造

```python
@dataclass
class TestCase:
    id: str                 # パラメータから決定的に生成（例: "flow=bug_triage,status=進行中"）
    params: dict[str, str]  # 例: {"flow": "bug_triage", "status": "進行中"}
    steps: list[Step]       # 関数展開済み・配列解決済み・when適用済みの確定命令列
```

- ケース ID をパラメータ値から決定的に生成することで、YAML に別ケースを追加・編集しても既存ケースの ID がずれにくくなります。

---

## 3. YAML シナリオ仕様

### 3.1. トップレベル構造

| セクション | 必須 | 状態 | 説明 |
| :--- | :---: | :---: | :--- |
| `URL` | 任意 | 実装済 | 起動時のベース URL（未指定時はデフォルト URL） |
| `Setup` | 任意 | **v2追加** | ケース実行前の前処理（または `Main` 内の `loop` より前の手順を前処理として扱う）。ログイン等のセッション再利用設定を含む |
| `Teardown` | 任意 | **v2追加** | 各ケース終了後の後片付け手順（テストデータ削除など） |
| `Functions` | 任意 | 実装済 | 再利用可能な操作ブロックのリスト |
| `Patterns` | 任意 | 実装済 | `Functions` を正規表現風の記法で組み合わせたパターン定義 |
| `Main` | 必須 | 実装済 | メインの操作手順および `loop` 定義 |

### 3.2. 動詞キー記法（v2推奨）と従来記法の互換

人間やエージェントが直感的に書けるよう、**動詞をキーにした記法**を基本とします。従来の `A` / `O` / `VAL` 形式も `loader.py` で同じ `Step` へ変換して後方互換を維持します。

```yaml
Main:
  - click: ログイン
  - fill:
      ログインID: manager
      パスワード: manager
  - click: ログイン
  - loop:
      - click: Issues
      - click: New issue
      - call: { pattern: ticket_flow, label: flow }
      - fill:
          Subject: "[テスト-${case_id}] 画面確認"
      - select:
          Status: ["新規", "進行中"]
          label: status
      - click: Create
      - expect:
          url: "/issues/"
          not_text: "error"
      - expect:
          when: { flow: bug_triage, status: 進行中 }
          text: "created."
          fields:
            Status: "進行中"
```

#### 従来キーとの対応と実装状況

| 動詞キー（v2推奨） | 従来キー（互換維持） | 状態 | 説明 |
| :--- | :--- | :---: | :--- |
| `click` / `dblclick` | `A: click` + `O:` | 実装済 | 要素をクリック（任意で `in:` / `near:` による範囲絞り込み） |
| `fill` | `A: input` + `O:` + `VAL:` | 実装済 | 入力欄へテキスト入力（複数項目を辞書でまとめて記述可） |
| `select` | `A: select` + `O:` + `VAL:` | 実装済 | セレクトボックスの選択肢を選択 |
| `wait` | `A: wait` + `O:` / `SEC:` | 実装済 | 原則 Playwright の自動待機に任せ、やむを得ない場合のみ使用 |
| `call` | `A: call` + `FUNC:` / `P:` | 実装済 | `Function` または `Pattern` の呼び出し |
| `expect`（`assert` 互換） | `assert:` | 実装済 | 期待結果の検証（`when:` 条件付き対応） |
| `save` | - | **v2追加** | 画面上の項目値やテキストを変数に保存 |
| `label` | `LABEL:` | **v2追加** | 配列項目・`Pattern` 呼び出し・`loop` の識別ハンドル |
| - | `S` / `PRED` / `SEL` / `TO` / `T` | 未使用 | 予約キー（実行系では未使用） |
| - | `drag` / `rclick` / `upload` | 未実装 | 将来拡張予定 |

---

## 4. `LABEL` と `when:` の統一仕様（v2）

### 4.1. `LABEL` の役割（1 種類に統一）

`when:` が参照する名前を **`LABEL` の 1 種類に統一** します。

- **配列を持つ操作**：`select: { Status: ["新規", "進行中"], label: status }`
- **`Pattern` 呼び出し**：`call: { pattern: ticket_flow, label: flow }`
- **`loop` ブロック**：`loop` に `label:` を付けてログや表の見出しに利用可能

#### 制約と静的検証（`loader.py`）
- 同一 `loop` スコープ内で `LABEL` 名の重複は不可（`ValueError`）。
- 推奨文字種：`[a-zA-Z0-9_]+`。
- `when:` に存在しない `LABEL` 名、または展開候補に存在しない値が書かれていた場合は実行前に `ValueError` で停止する。

### 4.2. `expect:`（`assert:`）と `when:` の評価ルール

- **評価位置**：操作列の中で `expect:` / `assert:` を書いた位置で評価する（途中画面の検証もループ末尾の検証も可能）。
- **`when:` の照合**：`when:` 内のキーは **すべて AND 条件**。各キーの値がリストの場合は **OR（いずれかに一致）**。
  - 展開時（`expander.py`）に `case.params` と照合し、条件に一致する `expect:` だけを `case.steps` に残す。
- **複数一致・検証ゼロの扱い**：
  - 複数の `expect:` の `when:` が一致した場合は、記述順に**すべて評価**する。
  - `when:` のない `expect:` は全ケースで評価される。
  - あるケースで **`expect:` が 1 つも残らない（検証ゼロ）** 場合は、サイレント合格を防ぐため警告またはエラーとする。

### 4.3. `expect:` 内の各検証キーと比較規則

| キー | 型 | 複数指定時の規則 | 判定内容 |
| :--- | :--- | :---: | :--- |
| `url` | `str` / `list[str]` | **AND**（すべて含む） | 現在の URL に指定文字列が含まれること |
| `text` | `str` / `list[str]` | **AND**（すべて含む） | ページ表示テキストに指定文字列が含まれること |
| `not_text` | `str` / `list[str]` | **AND**（いずれも含まない） | ページ表示テキストに指定文字列が含まれないこと |
| `fields` | `dict[str, str \| list[str]]` | **OR**（リストのどれかに一致） | ラベルに対応するフォーム要素または詳細画面項目の値が期待値と一致（または部分一致）すること |

---

## 5. 実行基盤仕様（Playwright 移行・ケース独立・変数）

### 5.1. 要素の解決順序と重複時エラー
Playwright へ移行し、テキスト指定（例：`click: ログイン`）は以下の優先順で要素を特定します：

1. ARIA Role（`button` / `link` / `tab` 等）のアクセシブル名
2. フォームの `<label>`
3. 要素の表示テキスト
4. `title` 属性

- **厳密モード（strict）**：同一条件に複数要素が一致した場合、先頭要素を黙って操作せず**候補一覧を出力してエラー**とする。
- **範囲絞り込み（任意）**：同名要素が複数ある画面では `in: "#content"` や `near: "Status"` などで対象範囲を限定できる。
- **自動待機**：要素の出現・可視・クリック可能状態の待機は Playwright の自動待機に任せる。
- **要素一覧の取得（エージェント支援）**：指定 URL の操作可能な要素一覧を出力する際は、Playwright の ARIA スナップショット機能を活用する。

### 5.2. ケースの独立性とセッション再利用
- **独立コンテキスト**：各 `TestCase` は新しい Playwright の `BrowserContext` で開始し、Cookie・`localStorage`・開いたタブなどの状態を次ケースへ持ち越さない。
- **セッション再利用（`storageState`）**：ログイン等の共通前処理（`Setup`）は初回に実行して `storageState` を保存し、2 ケース目以降はそれを読み込んでコンテキストを生成することで高速化する。
- **後片付け（`Teardown`）**：ケース終了時（成功・失敗問わず）に任意の後片付け手順を実行できる。

### 5.3. 変数とユニークな値
- **組み込み変数**：`${case_id}`、`${case_index}`、`${timestamp}` を入力値や期待値に埋め込める（同一題名の重複起票による誤判定を防止）。
- **動的値の保存と参照**：`save:` により画面上のテキストや URL の一部（例：起票されたチケット番号 `issue_id`）をケース内変数として保存し、後続の操作や `expect:`、`Teardown` で `${issue_id}` として利用できる。

---

## 6. テストランナー・CLI・レポート仕様

### 6.1. CLI オプション
```powershell
python main_routine.py <scenario.yml> [options]
```

| オプション | 説明 |
| :--- | :--- |
| `--dry-run` | ブラウザを起動せず、展開・ケース数表示・静的検証のみ実行する |
| `--case <id / index>` | 指定したケースのみ実行（失敗ケースの再実行用） |
| `--only <label=value>` | 指定条件に一致するケースのみ絞り込んで実行 |
| `--report <path.json>` | ケース単位の実行結果を JSON ファイルへ出力 |
| `--max-cases <N>` | 展開上限数（デフォルト例：1,000）。超過時は実行前エラー |

### 6.2. 失敗時の継続と終了コード
- あるケースで例外または `AssertionError` が発生しても、**全体を停止せず失敗ケースを記録して次のケースへ進む**。
- 失敗時は自動でスクリーンショットを保存する。
- 全ケース完了後に PASS / FAIL サマリーを表示し、全件 PASS なら終了コード `0`、1 件でも FAIL があれば非 `0` を返す。

### 6.3. ケース単位の JSON レポート形式
```json
{
  "scenario": "redmine_ops_scenario.yml",
  "total": 8,
  "passed": 7,
  "failed": 1,
  "cases": [
    {
      "case_id": "flow=bug_triage,status=進行中",
      "params": { "flow": "bug_triage", "status": "進行中" },
      "status": "FAIL",
      "failed_step": 12,
      "error": "Assert text failed: 'created.' not found on page",
      "screenshot": "artifacts/case_2_fail.png",
      "duration_ms": 4210
    }
  ]
}
```

### 6.4. 可視化コンバータ（期待結果列の統合）
- `yml_md_converter.py` / `yml_tsv_converter.py` は `expander.py` が生成した `list[TestCase]` をそのまま受け取る。
- 組み合わせ表には各 `LABEL` の値に加えて **`期待結果` 列**（そのケースに残った `expect:` の要約）を出力し、表と実際の実行内容の完全一致を保証する。

---

## 7. `Patterns` の文法仕様（現行維持）

[pattern_grammar.lark](pattern_grammar.lark) に従い、以下の拡張正規表現風記法を解析します。

| 記法 | 文法ルール | 意味 |
| :--- | :--- | :--- |
| 関数名 | `/[a-zA-Z0-9_]{1,30}/` | 呼び出す `Function` 名（英数字・アンダースコアのみ） |
| `A\|B` | `pextended_reg_exp "\|" pere_branch` | `A` または `B` の選択（OR） |
| `A B` | `pere_branch " " pere_expression` | `A` の後に `B` を順序付きで連結（各要素が複数候補を持つ場合は全組み合わせを展開） |
| `A{N}` | `"{" dup_count_max "}"` | `A` をちょうど `N` 回繰り返す（`N >= 1`） |
| `A{min,max}` | `"{" dup_count_min "," dup_count_max "}"` | `A` を `min` 回〜 `max` 回繰り返す（`min >= 0`, `max >= 1`） |
| `( ... )` | `"(" pextended_reg_exp ")"` | グループ化 |

- 有限回の展開を保証するため、上限のない繰り返し（`*`, `+`, `{1,}`）は禁止されています。
- 1 つの `loop` の総パターン数 $N$ は各 `Pattern` の展開数と各配列要素数の積となります。

---

## 8. 実装ロードマップ・将来拡張

### 実装の推奨順序
1. **展開の一元化（`model.py` / `loader.py` / `expander.py`）＆ `--dry-run`**：`list[TestCase]` を先に生成し、実行・表出力・`--dry-run`・静的検証の元を 1 か所にまとめる
2. **`LABEL` と `when:`**：ラベル 1 種類への統一、静的検証、表への期待結果列出力
3. **変数とユニークな値**：`${case_id}` / `${timestamp}` と `save:` による動的値参照
4. **動詞キー記法**：`click:` / `fill:` / `select:` / `expect:` の導入（従来記法も互換維持。※ `in:` / `near:` は Playwright 移行時に追加）
5. **Playwright 移行**：要素解決順序の実装、strict モード（重複時エラー）、`in:` / `near:` 絞り込み、自動待機、ARIA スナップショット出力
6. **ケースの独立化**：Playwright `BrowserContext` 分離、`Setup` / `Teardown`、`storageState` 再利用
7. **テストランナー化**：失敗時継続、スクリーンショット保存、JSON レポート、終了コード、`--case` / `--only`

### 将来拡張（余力があれば）
- **`exclude` / `constraints`**：`LABEL` を使って、ありえない組み合わせを除外する機能
- **`pairwise` モード**：全組み合わせ（直積）ではなく 2 因子網羅に抑えるモード（上限超過時の代替）
- **YAML 用 JSON Schema**：エディタ補完およびエージェントによる書式検証用スキーマの提供
- **`Function` の日本語表示名（`title:`）**：英数字のみの関数名とは別に、表や図へ出力する人間向け表示名を指定できる属性
