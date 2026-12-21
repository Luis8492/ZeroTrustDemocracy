# App

議会議事録の取得・解析を行うバックエンドコードを格納しています。

## 主なファイルとディレクトリ

- `fetch.py` - 各プラグインの fetcher を実行して議事録を取得
- `minute_analyzer.py` - 議事録の解析と構造化データへの変換
- `anonymizer.py` - `PIIs/` 内のリストを用いて個人情報を匿名化
- `municipal_modules/` - 自治体ごとの実装および共有基底クラス
  - `<municipality>/` - 各自治体の `config/`, `fetchers/`, `parsers/`
  - `base/` - 共通の基底クラス
- `PIIs/` - 個人情報リスト
- `raw_minutes/` - サンプル議事録テキスト
- `municipal_modules/<municipality>/config/name-party-table.csv` - 氏名と所属政党の対応表
