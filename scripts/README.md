# Scripts

補助スクリプト一覧です。`--municipality` を取るスクリプトは `<municipality>.yaml`
(バンドルされた `sample/` または `MUNICIPAL_MODULES_PATH` 経由の外部プラグイン) を
解決して動作します。各スクリプトはリポジトリのルートから実行してください。

## DB 初期化

### init_db.py

`<municipality>.yaml:db_path` で指定された SQLite ファイルにスキーマを作成します。

```bash
python scripts/init_db.py [municipality]   # 省略時 sample
```

## 評価データ生成 (フロントエンドの統計画面テスト用)

### generate_mock_evaluations.py

DB 内の全 QA に対しランダムな同意度 (-3〜+3) と重要度 (0〜3) を割り当てた
CSV を生成します。出力ファイルは統計画面の「CSV で読み込み」から取り込めます。

```bash
python scripts/generate_mock_evaluations.py [--db db/sample.db] [-o mock_evaluations.csv] [--seed 42]
```

## DB クリーンアップ

### remove_duplicates.py

`minutes` / `meetings` / `downloaded_minutes_url_helper` / `questions` の各
テーブルから重複行を削除します。同じ内容の行は id が最小 (最も古い) 行を残します。

ブラウザ側の評価は QA の id で保存されているため、`questions` から消した id は
`qa_id_aliases` テーブルに「消した id → 残した id」として記録します。エクスポート時に
`index.json` の `id_aliases` として配信され、フロントエンドが起動時に旧 id の評価を
残した QA へ付け替えます。既存の QA id は変わりません。

```bash
python scripts/remove_duplicates.py [--municipality sample]
```

対応表を記録しない旧版で重複を削除済みの DB は、削除前の DB のコピーと比べて
対応表を後から作れます (消えた id ごとに、同じ内容の現存 QA の最小 id を対応させる):

```bash
python scripts/remove_duplicates.py --municipality <name> --backfill-from <削除前の DB>
```

### remove_non_question_qas.py

`questions` テーブルから「◆」マーク (質問者発言) を含まない行を削除します。

```bash
python scripts/remove_non_question_qas.py [municipality]   # 省略時 sample
```

## 本番デプロイ用エクスポート

### export_static_data.py

SQLite から `frontend/public/data/` (または `--out` 指定先 / `EXPORT_OUTPUT_DIR`)
配下に静的 JSON (index + 会議別) を出力します。匿名化と政党解決はここで
適用されます。`index.json` には YAML config の `data_sources:` が転載され、
フロントエンドのフッター/Aboutに描画されます。また `id_aliases`
(`{"旧 id": 新 id}`) に `qa_id_aliases` テーブルと、エクスポート時に読み飛ばした
重複行の id を、配信する QA の id に解決して出力します。

```bash
python scripts/export_static_data.py [--municipality sample] [--out <dir>]
```

## 議会固有のデバッグスクリプトについて

`display_*_minute.py` や `quality_check_*` のような議会固有のデバッグスクリプトは
**各 private 運用リポジトリ側に置く**運用です。本フレームワークには汎用のもの
だけを残しています。
