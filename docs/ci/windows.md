# Windows CI の設置手順（P13-01）

リポジトリ管理者が GitHub のブラウザー画面で設置する。P13-01 では手順のみを提供する。

1. 対象リポジトリの Actions 設定と利用枠を確認する。非公開リポジトリでは Windows ランナーの消費量を考慮し、無料枠内かつ超過課金なしで運用できる場合に限り有効化する。新規契約や追加のシークレットは不要。
2. main の `.github/workflows/pytest.yml` を開き、編集ボタンから既存の `jobs:` 直下に以下を追加する。`pytest:` と同じインデントにそろえる。既存の Linux ジョブ、トリガー、読み取り専用権限は維持する。

```yaml
  windows:
    runs-on: windows-latest
    timeout-minutes: 10
    steps:
      - uses: actions/checkout@v4
        with:
          persist-credentials: false
      - uses: actions/setup-python@v5
        with:
          python-version: '3.12'
      - name: Install test dependencies
        run: python -m pip install -r tests/requirements.txt
      - name: Check Windows compatibility and demo
        run: >-
          python -m pytest -q
          tests/test_windows_compat.py tests/test_mock_demo.py
          tests/test_events.py tests/test_projection.py
          tests/test_read_api.py::test_read_endpoints
```

3. 新しいブランチにコミットし、PR を作成する。Actions の pytest で Linux と Windows の両ジョブが成功し、テストが収集・実行されたことをログで確認してからマージする。失敗時は対象テストを修正し、検証を免除しない。
4. ローカルで再現する場合は Windows の Python 3.12 環境でリポジトリ直下から上記の pip と pytest のコマンドを実行する。

Windows ジョブは互換分岐と demo、イベント、投影、API のスモークテストを対象とする。Linux 固有のプロセス・コンテナ試験は従来どおり Linux で行う。プロバイダーの実 CLI やログイン情報は使わない。

P13-07 では Windows 実機で日本語・空白入りのパス、Job Object による停止・タイムアウト後の子孫回収、同時起動の排他、実際の exe と npm の cmd シム、demo と UI の起動・停止、live-discover の動作を確認する。隔離検証が使えない場合は `isolation_blocked` と `isolation_unavailable_on_platform` が記録され、統合されないことも確認する。
