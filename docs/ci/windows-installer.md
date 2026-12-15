# Windows インストーラーのビルド（P13-02）

[Windows CI](windows.md) と同じ無料枠・超過課金なしの条件で、管理者が既存の Windows テスト後に以下のステップを追加できる。読み取り専用権限、資格情報を残さない checkout、Python 3.12 と既存のテストを維持する。生成物はランナー内に留める。

```yaml
      - uses: actions/setup-node@v4
        with:
          node-version: '24'
      - name: Test desktop lifecycle
        run: python -m pytest -q tests/test_desktop.py
      - name: Build desktop and installer
        shell: pwsh
        run: |
          python -m pip install -r installer/requirements-build.txt
          if ($LASTEXITCODE) { exit $LASTEXITCODE }
          python scripts/build_desktop.py
          if ($LASTEXITCODE) { exit $LASTEXITCODE }
          & "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe" installer\windows.iss
          if ($LASTEXITCODE) { exit $LASTEXITCODE }
          Get-FileHash dist\AIDevColony-Setup.exe
```

ローカルでは Windows x64 に Python 3.12、Node.js 24（npm）、日本語言語ファイル付き Inno Setup 6 を用意する。リポジトリ直下で新しい仮想環境を有効化し、`python -m pip install -r backend/requirements.txt` で実行時依存を入れる。CI では tests/requirements.txt 経由で導入済み。上のビルド用 PowerShell を実行する。ISCC の場所は導入先に合わせる。

スクリプトは npm ci、型検査と Vite ビルド、PyInstaller の順に実行する。dist 以下に AIDevColony.exe と AIDevColony-Setup.exe ができる。クリーンな checkout を使い、ローカルの .env を置かない。Linux では同じ Python スクリプトで Linux 用の動作確認のみ可能。更新時は AppId を固定し、AppVersion を更新する。

## P13-07 の実機確認

- 日本語と空白を含むユーザー名で管理者権限なしで導入し、両ショートカット、コンソール非表示、既定ブラウザー、ループバック限定、二重起動時の再表示を確認する。
- 空の DB から開始し、UI の終了後に待受・所有プロセス・展開先が残らないことを確認する。実 CLI の子孫回収と隔離不可時の統合拒否は windows.md の検証も行う。
- アプリを終了し、DB・設定・証拠に残した検証データが上書き更新、通常のアンインストール、再インストール後も保持されることを確認する。
