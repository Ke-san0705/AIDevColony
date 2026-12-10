# P9-03 レスポンシブ・真正性の検証記録

Issue #97。Chromium 156、CSS ピクセル、DPR 1、`prefers-reduced-motion: reduce` で検証した。この実行環境には運用者の実状態 DB がないため、既存 CLI で作成した一時 DEMO DB と既存のリプレイ用 DEMO フィクスチャを使用した。実状態 DB での最終照合はマージ後に監視側が行う。

## 画面と操作

| 証拠 | 表示 | Canvas | 操作領域の最小値 |
| --- | --- | --- | --- |
| [スマホ](demo-375.png) | 375×812、接続済み DEMO | 343×274 | 44×44 CSS px |
| [PC](demo-1440.png) | 1440×1080、接続済み DEMO | 約933×520 | 44×44 CSS px |
| [PC リプレイ](demo-replay-1440.png) | 1440×1080、DEMO の履歴を読み取り専用で表示 | 約933×520 | 44×44 CSS px |

- 両幅の既定倍率で7部屋と個体3体が収まり、横スクロールなし。描画された部屋名・個体 ID・状態ラベルは 13 CSS px で、横方向の文字圧縮なし。ボタン、セレクト、再生位置スライダー、アニメーション切替ラベル、詳細の開閉などを測定した。Canvas はキャラクターを中心とした幅・高さ各44px以上の当たり判定を持ち、絵の外側をスマホでタップ、PC でクリックして選択できた。
- WCAG の sRGB 相対輝度で前景色と背景色の比を算出した。Canvas ラベル `#e9f1fb` / `#151f2b` は **14.60:1**。表示中の DOM 文字の測定最小はロゴの `#99ebcd` / `#223b3c` で **8.60:1**。無効なボタンの `#aec0d3` / `#151f2b` は **8.93:1**。既存パレットを使用した。
- DEMO バッジ、セレクトと Canvas からの個体選択、詳細の根拠イベント、時系列、縮小・拡大・ドラッグによるパン・リセットを確認した。リプレイ中は制御ボタンが無効、目標更新フォームは非表示で、API への書き込みなし。リプレイの前後でイベント履歴は一致した。制御4種の送信とイベントへの反映は既存の Playwright テストで確認した。

## DEMO DB と表示の照合

`seed-demo --scenario bug` のあと、`tick --project local-demo --agent demo-implementer` を1回実行。実 API の `/api/projects/local-demo/snapshot/ui` と `/api/projects/local-demo/events?after=0` を照合した。撮影時のカーソルは **39**。個体の部屋は下表のとおりで、空室は0体。各個体の状態は `null` で、画面は「記録なし」、個体は立ち姿、モニターは消灯。プロジェクト全体の「待機 (WAITING)」はイベント39の状態で、個体状態とは独立している。

| 個体 ID | Projection の部屋 / 表示 | 部屋の根拠 event_id |
| --- | --- | --- |
| `demo-planner` | `development` / 開発室 | `4642968e-45c4-437e-8eb5-453564238363` |
| `demo-implementer` | `lounge` / ラウンジ | `4964ca8a-734a-46bc-bef6-8af7b97e7738` |
| `demo-reviewer` | `verification` / 検証室 | `04e068b4-4a6c-4a8b-8958-b894aa6bf810` |

カーソル **23** のリプレイでは、`message.recorded`（`e6f843d2-5767-449b-984e-a9915ea153c3`）時点の投影に従い、`demo-reviewer` を会議室に表示した。詳細の現在地と根拠 ID、部屋の人数、会話欄の記録が一致した。既存 AC-09 DEMO テストで切断時の「状態未確認」、再接続での追いつき、会話・検証根拠のイベントとの一致、同一カーソルでの Canvas 一致も確認した。

## 状態別の補足照合

既存の `frontend/tests/replay_server.py` が一時 DB に登録する DEMO フィクスチャを使い、`/api/projects/replay/snapshot/ui?through=…` とキャラクター描画を照合した。

| 証拠 | カーソル | 部屋（根拠） | 個体状態（根拠） | 描画 |
| --- | --- | --- | --- | --- |
| [稼働中](fixture-running.png) | 2 | 開発室（`event-2`） | `running`（`event-1`） | 稼働中、着席、モニター1台点灯 |
| [待機中](fixture-waiting.png) | 3 | ラウンジ（`event-3`） | `WAITING`（`event-3`） | 待機、立ち姿、点灯0台 |

観測した画面で部屋・状態に反する作業、移動、会話の演出は見られなかった。Canvas の遷移は既存の部屋変更時のみ（240ms）で、リプレイ・切断時・動きの低減設定では投影位置に即時切替する。停止・エラー系の個体状態は今回の撮影用データに含まれていない。

## テスト結果

- `python -m pytest -q` — 491 passed、1 skipped（Starlette の依存関係に関する非推奨警告1件）
- `npm --prefix frontend run build` — 成功
- `npm --prefix frontend test -- --workers=1` — 3 passed
- `npm --prefix frontend run test:ac09`（DEMO）— 1 passed
