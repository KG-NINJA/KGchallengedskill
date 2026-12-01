# Semantic Job Discovery Engine（SJDE）

[English documentation](README.md)

公開求人の職務内容を、KG-NINJA の公開 GitHub 実装と照合します。求人名や特定技術のキーワードを検索条件には使いません。求人本文の埋め込みで候補を絞り、モデルで職務・必須要件・勤務地・報酬・AI 利用方針を分解します。各職務に根拠と不足点を表示します。

## ローカルでの実行

Python 3.12、Git、起動済みの Ollama を用意し、リポジトリのルートで実行します。

```sh
python -m pip install -r sjde/requirements.txt
ollama pull qwen2.5:7b
ollama pull bge-m3
cp sjde/config.example.json sjde/config.local.json
python -m sjde --config sjde/config.local.json --collect-only
python -m sjde --config sjde/config.local.json
python -m sjde --config sjde/config.local.json --serve
```

`http://127.0.0.1:8766` では、求人の更新、勤務・雇用形態による絞り込み、登録済みボード上の公式 URL の個別評価ができます。Greenhouse、Lever（EU を含む）、Ashby の公開 API に対応しています。国内外の企業は `boards` に追加します。一般の採用ページを直接スクレイピングする機能はありません。静的な GitHub Pages では生成済み JSON の閲覧とローカルファイルの読み込みに対応します。掲載確認から7日を超えた求人はランキングに表示しません。

## 根拠と評価の読み方

- 公開 Git のファイル・コミット・原文引用を記録します。確認済みの引用が消えた場合、その能力は照合対象から外れます。GitHub API が使える環境では、最近の公開リポジトリも件数を制限して調査します。モデルが追加提案した能力は未検証として表示し、確認済みの根拠だけを照合に使います。
- 職務適合35%、根拠25%、AIを使う職場環境20%、能力の転用10%、希望条件10%で計算します。この値は適合度の目安です。AI 製品や宣伝だけでは、実際に AI ツールを使える職場として加点しません。
- 未確認の資格、就労資格、日本からのリモート勤務可否、報酬は不明として扱います。個別に確認した必須要件はローカル設定の `reviewed_requirements` に掲載 ID、原文引用、`MET` または `UNMET` を設定できます。確認済みの必須要件を満たさない求人は推薦対象から外れます。
- 設定と通常のレポートは非公開で管理してください。共有用の `--public` は希望条件による調整と個別の資格判定を除外します。

## 自動実行と外部 API

`main` 上の GitHub Actions で手動実行できます。既定の収集のみのモードはモデルを呼び出しません。外部サービスの利用は別途承認し、`SJDE_ALLOW_EXTERNAL=true` とプロバイダーの変数、`SJDE_API_KEY` シークレットを設定してください。スケジュールは `SJDE_SCHEDULE_ENABLED=true` で有効になります。ワークフローは共有用 JSON を成果物として出力します。求人への自動応募や個人情報の送信はありません。詳細な設定と制約は [英語版](README.md) を参照してください。
