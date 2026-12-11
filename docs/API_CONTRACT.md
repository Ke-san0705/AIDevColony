# AI Dev Colony API v1

```sh
python -m pip install -r backend/requirements.txt
python -m backend seed-demo --db demo.db
python -m backend serve --db demo.db --port 8765
```

サーバーは `127.0.0.1` にバインドする。起動中の OpenAPI 3.1 は
`/openapi.json`、対話型ドキュメントは `/docs` で参照できる。

| GET | 応答 |
| --- | --- |
| `/api/projects` | プロジェクト一覧。ID 順 |
| `/api/projects/{id}/snapshot` | `project_id`、`sequence`、既存チェックポイントと後続イベントから復元した `state` |
| `/api/projects/{id}/snapshot/ui` | 個体、議論、予算、モード、同期カーソルを含む UI 投影 |
| `/api/projects/{id}/bridge` | ライブの橋渡し状態。個体 ID ごとに `provider`、`event_id`、`state`（`waiting` / `running`）。該当なしは空オブジェクト |
| `/api/projects/{id}/events?after=0` | v1 イベント配列と `next_cursor` |
| `/api/projects/{id}/events/stream?after=0` | v1 イベントの SSE |
| `/api/agents/{id}`、`/api/tasks/{id}`、`/api/runs/{id}` | ID、プロジェクト、保存済み `record`、関連 `events` |
| `/api/projects/{id}/timeline?after=0` | 全種類のイベントを再生順に返す。形式は events と共通 |
| `/api/projects/{id}/budget` | UTC 当日の予約済みプロバイダー呼び出し数、全日の有効予約数、保存済みポリシーの `limits` と `consumption` |
| `/healthz` | HTTP プロセスが応答可能なら `{"status":"ok"}` |
| `/readyz` | 既存の SQLite DB と読み取りに必要なテーブルにアクセスできれば `{"status":"ok"}`。アクセス不可なら 503 |

詳細 API の `record` は、対象がイベントにのみ存在する場合は `null`。
同じ ID が複数プロジェクトにある場合は 409 を返す。`?project_id=...` で対象を指定できる。
予算の呼び出し数は解放済み予約を含む。DB にポリシーが紐づいていない場合は
`limits` と `consumption` が `null` になる。

## ローカル制御

`POST /api/projects/{id}/commands` は `application/json` を受け付ける。
`command` は `pause`、`resume`、`stop`、`set_goal` のいずれか。
空白以外の `idempotency_key`（最大 128 文字）は必須。
`set_goal` には空白以外の `goal`（最大 2048 文字）も指定する。

- 成功時は確定済みの v1 監査イベントを 200 で返す。プロジェクト内で同じキーと同じ入力を再送すると、元のイベントを返す。入力の異なるキーの再利用は 409。
- `pause` と `stop` は新規のタスク開始・実行予約を拒否する。監査イベントはいずれも `system.paused` で、`payload.to` はそれぞれ `PAUSED` と `STOPPED`。進行中の処理は既存ランナーの期限と終了処理に従う。
- `resume` は既存の予算・ポリシー制約のもとで新規実行の受付を再開し、`system.resumed` を記録する。予算枯渇・機能低下からの復旧が必要な場合や、許可されない状態遷移は 409。
- `set_goal` は保存した目標を更新し、`payload.command: "set_goal"` を含む `run.checkpointed` を記録する。監査イベントの `source` は `local_operator`。
- 制御リクエストの接続元と Host はループバックに限る。ブラウザーから送られる Origin が同一オリジンでない場合は 403。

## カーソルと SSE

- 初回はスナップショットを読み、続きの `after` に `sequence` を指定する。
  ログの先頭から読むときは 0 を指定する。カーソルはプロジェクト単位で単調増加する整数。
- 観察 UI は `/snapshot/ui` の `last_sync_cursor` を使用する。SSE の新着・再接続時は投影を再取得し、同じカーソルまでのイベントを追記する。
- リプレイの `/snapshot/ui?through=<cursor>` は指定カーソル以下の確定イベントだけを投影する。`through=0` は開始前、
  省略時は最新の投影を返す。
- JSON は `sequence > after` のコミット済みイベントを昇順で返す。
  `next_cursor` は末尾の `sequence` で、空の応答では指定した `after` と同じ。
- SSE は同じ条件で履歴を配信し、接続中に追加されたコミット済みイベントを続けて配信する。
  各フレームの `id` は十進数の `sequence`、`data` は JSON の v1 イベント。
  接続時とアイドル時には SSE コメントを送る。
- SSE 再接続で `Last-Event-ID` が指定された場合、その値から再開する。
  JSON 補完と SSE が重複したときは、クライアントで `event_id` または
  `(project_id, sequence)` を使って重複を除く。カーソルは連続して適用できた位置まで進める。
- イベントの詳細は [EVENT_SCHEMA.md](EVENT_SCHEMA.md) を参照。

## OpenAPI 3.1

以下の JSON は `GET /openapi.json` の契約スナップショット。テストで実装の出力との一致を検証する。

```json
{
  "openapi": "3.1.0",
  "info": {"title": "AI Dev Colony API", "version": "1.0.0"},
  "paths": {
      "/api/projects/{id}/bridge": {
        "get": {
          "summary": "Bridge Activity",
          "operationId": "bridge_activity_api_projects__id__bridge_get",
          "parameters": [
            {
              "name": "id",
              "in": "path",
              "required": true,
              "schema": {
                "type": "string",
                "minLength": 1,
                "title": "Id"
              }
            }
          ],
          "responses": {
            "200": {
              "description": "Successful Response",
              "content": {
                "application/json": {
                  "schema": {
                    "type": "object",
                    "additionalProperties": {
                      "$ref": "#/components/schemas/Activity"
                    },
                    "title": "Response Bridge Activity Api Projects  Id  Bridge Get"
                  }
                }
              }
            },
            "503": {
              "description": "Event store unavailable.",
              "content": {
                "application/json": {
                  "schema": {
                    "$ref": "#/components/schemas/Error"
                  }
                }
              }
            },
            "404": {
              "description": "Project or entity not found.",
              "content": {
                "application/json": {
                  "schema": {
                    "$ref": "#/components/schemas/Error"
                  }
                }
              }
            },
            "422": {
              "description": "Request validation failed.",
              "content": {
                "application/json": {
                  "schema": {
                    "$ref": "#/components/schemas/InvalidRequest"
                  }
                }
              }
            }
          }
        }
      },
    "/api/projects/{id}/snapshot/ui": {
      "get": {
        "summary": "Ui Snapshot",
        "operationId": "ui_snapshot_api_projects__id__snapshot_ui_get",
        "parameters": [
          {
            "name": "id",
            "in": "path",
            "required": true,
            "schema": {
              "type": "string",
              "minLength": 1,
              "title": "Id"
            }
          },
          {
            "name": "through",
            "in": "query",
            "required": false,
            "schema": {
              "type": "integer",
              "maximum": 9223372036854775807,
              "minimum": 0,
              "description": "Inclusive project sequence.",
              "default": 9223372036854775807,
              "title": "Through"
            },
            "description": "Inclusive project sequence."
          }
        ],
        "responses": {
          "200": {
            "description": "Successful Response",
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/ProjectView"
                }
              }
            }
          },
          "503": {
            "description": "Event store unavailable.",
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/Error"
                }
              }
            }
          },
          "404": {
            "description": "Project or entity not found.",
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/Error"
                }
              }
            }
          },
          "422": {
            "description": "Request validation failed.",
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/InvalidRequest"
                }
              }
            }
          }
        }
      }
    },
    "/healthz": {
      "get": {
        "summary": "Health",
        "operationId": "health_healthz_get",
        "responses": {
          "200": {
            "description": "Successful Response",
            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Health"}}}
          }
        }
      }
    },
    "/readyz": {
      "get": {
        "summary": "Ready",
        "operationId": "ready_readyz_get",
        "responses": {
          "200": {
            "description": "Successful Response",
            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Health"}}}
          },
          "503": {
            "description": "Event store unavailable.",
            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}}
          }
        }
      }
    },
    "/api/projects": {
      "get": {
        "summary": "Projects",
        "operationId": "projects_api_projects_get",
        "responses": {
          "200": {
            "description": "Successful Response",
            "content": {
              "application/json": {
                "schema": {
                  "items": {"$ref": "#/components/schemas/Project"},
                  "type": "array",
                  "title": "Response Projects Api Projects Get"
                }
              }
            }
          },
          "503": {
            "description": "Event store unavailable.",
            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}}
          }
        }
      }
    },
    "/api/projects/{id}/snapshot": {
      "get": {
        "summary": "Snapshot",
        "operationId": "snapshot_api_projects__id__snapshot_get",
        "parameters": [
          {
            "name": "id",
            "in": "path",
            "required": true,
            "schema": {"type": "string", "minLength": 1, "title": "Id"}
          }
        ],
        "responses": {
          "200": {
            "description": "Successful Response",
            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Snapshot"}}}
          },
          "503": {
            "description": "Event store unavailable.",
            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}}
          },
          "404": {
            "description": "Project or entity not found.",
            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}}
          },
          "422": {
            "description": "Request validation failed.",
            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/InvalidRequest"}}}
          }
        }
      }
    },
    "/api/projects/{id}/events": {
      "get": {
        "summary": "Events",
        "operationId": "events_api_projects__id__events_get",
        "parameters": [
          {
            "name": "id",
            "in": "path",
            "required": true,
            "schema": {"type": "string", "minLength": 1, "title": "Id"}
          },
          {
            "name": "after",
            "in": "query",
            "required": false,
            "schema": {
              "type": "integer",
              "maximum": 9223372036854775807,
              "minimum": 0,
              "description": "Exclusive project sequence.",
              "default": 0,
              "title": "After"
            },
            "description": "Exclusive project sequence."
          }
        ],
        "responses": {
          "200": {
            "description": "Successful Response",
            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/EventPage"}}}
          },
          "503": {
            "description": "Event store unavailable.",
            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}}
          },
          "404": {
            "description": "Project or entity not found.",
            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}}
          },
          "422": {
            "description": "Request validation failed.",
            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/InvalidRequest"}}}
          }
        }
      }
    },
    "/api/projects/{id}/commands": {
      "post": {
        "summary": "Command",
        "description": "Apply a local command and return its persisted audit event.",
        "operationId": "command_api_projects__id__commands_post",
        "parameters": [
          {
            "name": "id",
            "in": "path",
            "required": true,
            "schema": {
              "type": "string",
              "minLength": 1,
              "title": "Id"
            }
          }
        ],
        "requestBody": {
          "required": true,
          "content": {
            "application/json": {
              "schema": {
                "$ref": "#/components/schemas/ProjectCommand"
              }
            }
          }
        },
        "responses": {
          "200": {
            "description": "Successful Response",
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/Event"
                }
              }
            }
          },
          "503": {
            "description": "Event store unavailable.",
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/Error"
                }
              }
            }
          },
          "404": {
            "description": "Project or entity not found.",
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/Error"
                }
              }
            }
          },
          "422": {
            "description": "Request validation failed.",
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/InvalidRequest"
                }
              }
            }
          },
          "403": {
            "description": "Client or origin is not local.",
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/Error"
                }
              }
            }
          },
          "409": {
            "description": "Conflicting key or organization state.",
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/Error"
                }
              }
            }
          },
          "415": {
            "description": "Content type must be application/json.",
            "content": {
              "application/json": {
                "schema": {
                  "$ref": "#/components/schemas/Error"
                }
              }
            }
          }
        }
      }
    },
    "/api/projects/{id}/timeline": {
      "get": {
        "summary": "Timeline",
        "description": "Read timeline entries in replay order, including all event types.",
        "operationId": "timeline_api_projects__id__timeline_get",
        "parameters": [
          {
            "name": "id",
            "in": "path",
            "required": true,
            "schema": {"type": "string", "minLength": 1, "title": "Id"}
          },
          {
            "name": "after",
            "in": "query",
            "required": false,
            "schema": {
              "type": "integer",
              "maximum": 9223372036854775807,
              "minimum": 0,
              "description": "Exclusive project sequence.",
              "default": 0,
              "title": "After"
            },
            "description": "Exclusive project sequence."
          }
        ],
        "responses": {
          "200": {
            "description": "Successful Response",
            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/EventPage"}}}
          },
          "503": {
            "description": "Event store unavailable.",
            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}}
          },
          "404": {
            "description": "Project or entity not found.",
            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}}
          },
          "422": {
            "description": "Request validation failed.",
            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/InvalidRequest"}}}
          }
        }
      }
    },
    "/api/projects/{id}/events/stream": {
      "get": {
        "summary": "Stream",
        "operationId": "stream_api_projects__id__events_stream_get",
        "parameters": [
          {
            "name": "id",
            "in": "path",
            "required": true,
            "schema": {"type": "string", "minLength": 1, "title": "Id"}
          },
          {
            "name": "after",
            "in": "query",
            "required": false,
            "schema": {
              "type": "integer",
              "maximum": 9223372036854775807,
              "minimum": 0,
              "description": "Exclusive project sequence.",
              "default": 0,
              "title": "After"
            },
            "description": "Exclusive project sequence."
          },
          {
            "name": "Last-Event-ID",
            "in": "header",
            "required": false,
            "schema": {
              "anyOf": [{"type": "integer", "maximum": 9223372036854775807, "minimum": 0}, {"type": "null"}],
              "description": "Resume cursor. Takes precedence over after.",
              "title": "Last-Event-Id"
            },
            "description": "Resume cursor. Takes precedence over after."
          }
        ],
        "responses": {
          "200": {
            "description": "SSE frames with sequence in id and one v1 Event as JSON in data.",
            "content": {"text/event-stream": {"schema": {"type": "string"}}}
          },
          "503": {
            "description": "Event store unavailable.",
            "content": {"text/event-stream": {"schema": {"$ref": "#/components/schemas/Error"}}}
          },
          "404": {
            "description": "Project or entity not found.",
            "content": {"text/event-stream": {"schema": {"$ref": "#/components/schemas/Error"}}}
          },
          "422": {
            "description": "Request validation failed.",
            "content": {"text/event-stream": {"schema": {"$ref": "#/components/schemas/InvalidRequest"}}}
          }
        }
      }
    },
    "/api/agents/{id}": {
      "get": {
        "summary": "Agent",
        "operationId": "agent_api_agents__id__get",
        "parameters": [
          {"name": "id", "in": "path", "required": true, "schema": {"type": "string", "title": "Id"}},
          {
            "name": "project_id",
            "in": "query",
            "required": false,
            "schema": {
              "anyOf": [{"type": "string"}, {"type": "null"}],
              "description": "Disambiguate an ID by project.",
              "title": "Project Id"
            },
            "description": "Disambiguate an ID by project."
          }
        ],
        "responses": {
          "200": {
            "description": "Successful Response",
            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/AgentDetail"}}}
          },
          "503": {
            "description": "Event store unavailable.",
            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}}
          },
          "404": {
            "description": "Project or entity not found.",
            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}}
          },
          "422": {
            "description": "Request validation failed.",
            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/InvalidRequest"}}}
          },
          "409": {
            "description": "ID exists in multiple projects. Supply project_id.",
            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}}
          }
        }
      }
    },
    "/api/tasks/{id}": {
      "get": {
        "summary": "Task",
        "operationId": "task_api_tasks__id__get",
        "parameters": [
          {"name": "id", "in": "path", "required": true, "schema": {"type": "string", "title": "Id"}},
          {
            "name": "project_id",
            "in": "query",
            "required": false,
            "schema": {
              "anyOf": [{"type": "string"}, {"type": "null"}],
              "description": "Disambiguate an ID by project.",
              "title": "Project Id"
            },
            "description": "Disambiguate an ID by project."
          }
        ],
        "responses": {
          "200": {
            "description": "Successful Response",
            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/TaskDetail"}}}
          },
          "503": {
            "description": "Event store unavailable.",
            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}}
          },
          "404": {
            "description": "Project or entity not found.",
            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}}
          },
          "422": {
            "description": "Request validation failed.",
            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/InvalidRequest"}}}
          },
          "409": {
            "description": "ID exists in multiple projects. Supply project_id.",
            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}}
          }
        }
      }
    },
    "/api/runs/{id}": {
      "get": {
        "summary": "Run",
        "operationId": "run_api_runs__id__get",
        "parameters": [
          {"name": "id", "in": "path", "required": true, "schema": {"type": "string", "title": "Id"}},
          {
            "name": "project_id",
            "in": "query",
            "required": false,
            "schema": {
              "anyOf": [{"type": "string"}, {"type": "null"}],
              "description": "Disambiguate an ID by project.",
              "title": "Project Id"
            },
            "description": "Disambiguate an ID by project."
          }
        ],
        "responses": {
          "200": {
            "description": "Successful Response",
            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/RunDetail"}}}
          },
          "503": {
            "description": "Event store unavailable.",
            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}}
          },
          "404": {
            "description": "Project or entity not found.",
            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}}
          },
          "422": {
            "description": "Request validation failed.",
            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/InvalidRequest"}}}
          },
          "409": {
            "description": "ID exists in multiple projects. Supply project_id.",
            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}}
          }
        }
      }
    },
    "/api/projects/{id}/budget": {
      "get": {
        "summary": "Budget",
        "operationId": "budget_api_projects__id__budget_get",
        "parameters": [
          {
            "name": "id",
            "in": "path",
            "required": true,
            "schema": {"type": "string", "minLength": 1, "title": "Id"}
          }
        ],
        "responses": {
          "200": {
            "description": "Successful Response",
            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Budget"}}}
          },
          "503": {
            "description": "Event store unavailable.",
            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}}
          },
          "404": {
            "description": "Project or entity not found.",
            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}}
          },
          "422": {
            "description": "Request validation failed.",
            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/InvalidRequest"}}}
          }
        }
      }
    }
  },
  "components": {
    "schemas": {
      "Activity": {
        "properties": {
          "provider": {
            "type": "string",
            "enum": [
              "codex-bridge",
              "claude-bridge"
            ],
            "title": "Provider"
          },
          "event_id": {
            "type": "string",
            "title": "Event Id"
          },
          "state": {
            "type": "string",
            "enum": [
              "waiting",
              "running"
            ],
            "title": "State"
          }
        },
        "additionalProperties": false,
        "type": "object",
        "required": [
          "provider",
          "event_id",
          "state"
        ],
        "title": "Activity"
      },
      "AgentView": {
        "properties": {
          "event_id": {
            "type": "string",
            "title": "Event Id"
          },
          "mode": {
            "type": "string",
            "enum": [
              "demo",
              "replay",
              "live"
            ],
            "title": "Mode"
          },
          "room": {
            "$ref": "#/components/schemas/Fact_Room_"
          },
          "role": {
            "anyOf": [
              {
                "$ref": "#/components/schemas/Fact_Union_str__NoneType__"
              },
              {
                "type": "null"
              }
            ]
          },
          "status": {
            "anyOf": [
              {
                "$ref": "#/components/schemas/Fact_str_"
              },
              {
                "type": "null"
              }
            ]
          },
          "provider": {
            "anyOf": [
              {
                "$ref": "#/components/schemas/Fact_str_"
              },
              {
                "type": "null"
              }
            ]
          },
          "model": {
            "anyOf": [
              {
                "$ref": "#/components/schemas/Fact_str_"
              },
              {
                "type": "null"
              }
            ]
          },
          "session_ref": {
            "anyOf": [
              {
                "$ref": "#/components/schemas/Fact_str_"
              },
              {
                "type": "null"
              }
            ]
          },
          "task_ids": {
            "items": {
              "$ref": "#/components/schemas/Fact_str_"
            },
            "type": "array",
            "title": "Task Ids"
          },
          "usage": {
            "items": {
              "$ref": "#/components/schemas/Fact_dict_str__JsonValue__"
            },
            "type": "array",
            "title": "Usage"
          }
        },
        "type": "object",
        "required": [
          "event_id",
          "mode",
          "room"
        ],
        "title": "AgentView"
      },
      "BudgetView": {
        "properties": {
          "remaining": {
            "anyOf": [
              {
                "$ref": "#/components/schemas/Fact_JsonValue_"
              },
              {
                "type": "null"
              }
            ]
          },
          "consumption": {
            "anyOf": [
              {
                "$ref": "#/components/schemas/Fact_JsonValue_"
              },
              {
                "type": "null"
              }
            ]
          },
          "reservations": {
            "items": {
              "$ref": "#/components/schemas/Fact_dict_str__JsonValue__"
            },
            "type": "array",
            "title": "Reservations"
          }
        },
        "type": "object",
        "title": "BudgetView"
      },
      "DiscussionEntry": {
        "properties": {
          "event_id": {
            "type": "string",
            "title": "Event Id"
          },
          "mode": {
            "type": "string",
            "enum": [
              "demo",
              "replay",
              "live"
            ],
            "title": "Mode"
          },
          "type": {
            "$ref": "#/components/schemas/EventType"
          },
          "agent_id": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Agent Id"
          },
          "fields": {
            "additionalProperties": {
              "$ref": "#/components/schemas/JsonValue"
            },
            "type": "object",
            "title": "Fields"
          }
        },
        "type": "object",
        "required": [
          "event_id",
          "mode",
          "type",
          "agent_id",
          "fields"
        ],
        "title": "DiscussionEntry"
      },
      "DiscussionView": {
        "properties": {
          "event_id": {
            "type": "string",
            "title": "Event Id"
          },
          "mode": {
            "type": "string",
            "enum": [
              "demo",
              "replay",
              "live"
            ],
            "title": "Mode"
          },
          "task_id": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Task Id"
          },
          "correlation_id": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Correlation Id"
          },
          "entries": {
            "items": {
              "$ref": "#/components/schemas/DiscussionEntry"
            },
            "type": "array",
            "title": "Entries"
          }
        },
        "type": "object",
        "required": [
          "event_id",
          "mode",
          "task_id",
          "correlation_id"
        ],
        "title": "DiscussionView"
      },
      "Fact_JsonValue_": {
        "properties": {
          "event_id": {
            "type": "string",
            "title": "Event Id"
          },
          "mode": {
            "type": "string",
            "enum": [
              "demo",
              "replay",
              "live"
            ],
            "title": "Mode"
          },
          "value": {
            "$ref": "#/components/schemas/JsonValue"
          }
        },
        "type": "object",
        "required": [
          "event_id",
          "mode",
          "value"
        ],
        "title": "Fact[JsonValue]"
      },
      "Fact_Literal__demo____replay____live___": {
        "properties": {
          "event_id": {
            "type": "string",
            "title": "Event Id"
          },
          "mode": {
            "type": "string",
            "enum": [
              "demo",
              "replay",
              "live"
            ],
            "title": "Mode"
          },
          "value": {
            "type": "string",
            "enum": [
              "demo",
              "replay",
              "live"
            ],
            "title": "Value"
          }
        },
        "type": "object",
        "required": [
          "event_id",
          "mode",
          "value"
        ],
        "title": "Fact[Literal['demo', 'replay', 'live']]"
      },
      "Fact_OrganizationState_": {
        "properties": {
          "event_id": {
            "type": "string",
            "title": "Event Id"
          },
          "mode": {
            "type": "string",
            "enum": [
              "demo",
              "replay",
              "live"
            ],
            "title": "Mode"
          },
          "value": {
            "$ref": "#/components/schemas/OrganizationState"
          }
        },
        "type": "object",
        "required": [
          "event_id",
          "mode",
          "value"
        ],
        "title": "Fact[OrganizationState]"
      },
      "Fact_Room_": {
        "properties": {
          "event_id": {
            "type": "string",
            "title": "Event Id"
          },
          "mode": {
            "type": "string",
            "enum": [
              "demo",
              "replay",
              "live"
            ],
            "title": "Mode"
          },
          "value": {
            "$ref": "#/components/schemas/Room"
          }
        },
        "type": "object",
        "required": [
          "event_id",
          "mode",
          "value"
        ],
        "title": "Fact[Room]"
      },
      "Fact_TaskState_": {
        "properties": {
          "event_id": {
            "type": "string",
            "title": "Event Id"
          },
          "mode": {
            "type": "string",
            "enum": [
              "demo",
              "replay",
              "live"
            ],
            "title": "Mode"
          },
          "value": {
            "$ref": "#/components/schemas/TaskState"
          }
        },
        "type": "object",
        "required": [
          "event_id",
          "mode",
          "value"
        ],
        "title": "Fact[TaskState]"
      },
      "Fact_Union_str__NoneType__": {
        "properties": {
          "event_id": {
            "type": "string",
            "title": "Event Id"
          },
          "mode": {
            "type": "string",
            "enum": [
              "demo",
              "replay",
              "live"
            ],
            "title": "Mode"
          },
          "value": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Value"
          }
        },
        "type": "object",
        "required": [
          "event_id",
          "mode",
          "value"
        ],
        "title": "Fact[Union[str, NoneType]]"
      },
      "Fact_dict_str__JsonValue__": {
        "properties": {
          "event_id": {
            "type": "string",
            "title": "Event Id"
          },
          "mode": {
            "type": "string",
            "enum": [
              "demo",
              "replay",
              "live"
            ],
            "title": "Mode"
          },
          "value": {
            "additionalProperties": {
              "$ref": "#/components/schemas/JsonValue"
            },
            "type": "object",
            "title": "Value"
          }
        },
        "type": "object",
        "required": [
          "event_id",
          "mode",
          "value"
        ],
        "title": "Fact[dict[str, JsonValue]]"
      },
      "Fact_int_": {
        "properties": {
          "event_id": {
            "type": "string",
            "title": "Event Id"
          },
          "mode": {
            "type": "string",
            "enum": [
              "demo",
              "replay",
              "live"
            ],
            "title": "Mode"
          },
          "value": {
            "type": "integer",
            "title": "Value"
          }
        },
        "type": "object",
        "required": [
          "event_id",
          "mode",
          "value"
        ],
        "title": "Fact[int]"
      },
      "Fact_str_": {
        "properties": {
          "event_id": {
            "type": "string",
            "title": "Event Id"
          },
          "mode": {
            "type": "string",
            "enum": [
              "demo",
              "replay",
              "live"
            ],
            "title": "Mode"
          },
          "value": {
            "type": "string",
            "title": "Value"
          }
        },
        "type": "object",
        "required": [
          "event_id",
          "mode",
          "value"
        ],
        "title": "Fact[str]"
      },
      "OrganizationState": {
        "type": "string",
        "enum": [
          "RUNNING",
          "IDLE",
          "PAUSING",
          "PAUSED",
          "STOPPING",
          "STOPPED",
          "BUDGET_EXHAUSTED",
          "DEGRADED"
        ],
        "title": "OrganizationState"
      },
      "ProjectCommand": {
        "properties": {
          "command": {
            "type": "string",
            "enum": [
              "pause",
              "resume",
              "stop",
              "set_goal"
            ],
            "title": "Command"
          },
          "idempotency_key": {
            "type": "string",
            "maxLength": 128,
            "minLength": 1,
            "title": "Idempotency Key"
          },
          "goal": {
            "anyOf": [
              {
                "type": "string",
                "maxLength": 2048,
                "minLength": 1
              },
              {
                "type": "null"
              }
            ],
            "title": "Goal"
          }
        },
        "additionalProperties": false,
        "type": "object",
        "required": [
          "command",
          "idempotency_key"
        ],
        "title": "ProjectCommand"
      },
      "ProjectView": {
        "properties": {
          "project_id": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Project Id"
          },
          "agents": {
            "additionalProperties": {
              "$ref": "#/components/schemas/AgentView"
            },
            "type": "object",
            "title": "Agents"
          },
          "tasks": {
            "additionalProperties": {
              "$ref": "#/components/schemas/TaskView"
            },
            "type": "object",
            "title": "Tasks"
          },
          "discussions": {
            "additionalProperties": {
              "$ref": "#/components/schemas/DiscussionView"
            },
            "type": "object",
            "title": "Discussions"
          },
          "budget": {
            "$ref": "#/components/schemas/BudgetView"
          },
          "organization_state": {
            "anyOf": [
              {
                "$ref": "#/components/schemas/Fact_OrganizationState_"
              },
              {
                "type": "null"
              }
            ]
          },
          "goal": {
            "anyOf": [
              {
                "$ref": "#/components/schemas/Fact_str_"
              },
              {
                "type": "null"
              }
            ]
          },
          "activity_state": {
            "anyOf": [
              {
                "$ref": "#/components/schemas/Fact_str_"
              },
              {
                "type": "null"
              }
            ]
          },
          "mode": {
            "anyOf": [
              {
                "$ref": "#/components/schemas/Fact_Literal__demo____replay____live___"
              },
              {
                "type": "null"
              }
            ]
          },
          "last_sync_cursor": {
            "type": "integer",
            "title": "Last Sync Cursor",
            "default": 0
          },
          "last_sync_event_id": {
            "anyOf": [
              {
                "type": "string"
              },
              {
                "type": "null"
              }
            ],
            "title": "Last Sync Event Id"
          },
          "last_sync_timestamp": {
            "anyOf": [
              {
                "type": "string",
                "format": "date-time"
              },
              {
                "type": "null"
              }
            ],
            "title": "Last Sync Timestamp"
          }
        },
        "type": "object",
        "title": "ProjectView"
      },
      "Room": {
        "type": "string",
        "enum": [
          "meeting",
          "development",
          "research",
          "experiment",
          "library",
          "verification",
          "lounge"
        ],
        "title": "Room"
      },
      "TaskState": {
        "type": "string",
        "enum": [
          "PROPOSED",
          "READY",
          "CLAIMED",
          "RUNNING",
          "VERIFYING",
          "REVIEWING",
          "INTEGRATING",
          "SUCCEEDED",
          "RETRY_WAIT",
          "BLOCKED",
          "FAILED",
          "CANCELLED"
        ],
        "title": "TaskState"
      },
      "TaskView": {
        "properties": {
          "event_id": {
            "type": "string",
            "title": "Event Id"
          },
          "mode": {
            "type": "string",
            "enum": [
              "demo",
              "replay",
              "live"
            ],
            "title": "Mode"
          },
          "state": {
            "anyOf": [
              {
                "$ref": "#/components/schemas/Fact_TaskState_"
              },
              {
                "type": "null"
              }
            ]
          },
          "assignee": {
            "anyOf": [
              {
                "$ref": "#/components/schemas/Fact_Union_str__NoneType__"
              },
              {
                "type": "null"
              }
            ]
          },
          "attempts": {
            "anyOf": [
              {
                "$ref": "#/components/schemas/Fact_int_"
              },
              {
                "type": "null"
              }
            ]
          },
          "evidence": {
            "items": {
              "$ref": "#/components/schemas/Fact_dict_str__JsonValue__"
            },
            "type": "array",
            "title": "Evidence"
          }
        },
        "type": "object",
        "required": [
          "event_id",
          "mode"
        ],
        "title": "TaskView"
      },
      "Agent": {
        "properties": {
          "provider": {"type": "string", "title": "Provider"},
          "model": {"type": "string", "title": "Model"},
          "capabilities": {"items": {"$ref": "#/components/schemas/JsonValue"}, "type": "array", "title": "Capabilities"},
          "active_roles": {"items": {"$ref": "#/components/schemas/JsonValue"}, "type": "array", "title": "Active Roles"},
          "status": {"type": "string", "title": "Status"},
          "session_ref": {"anyOf": [{"type": "string"}, {"type": "null"}], "title": "Session Ref"}
        },
        "type": "object",
        "required": ["provider", "model", "capabilities", "active_roles", "status", "session_ref"],
        "title": "Agent"
      },
      "AgentDetail": {
        "properties": {
          "project_id": {"type": "string", "title": "Project Id"},
          "events": {"items": {"$ref": "#/components/schemas/Event"}, "type": "array", "title": "Events"},
          "agent_id": {"type": "string", "title": "Agent Id"},
          "record": {"anyOf": [{"$ref": "#/components/schemas/Agent"}, {"type": "null"}]}
        },
        "type": "object",
        "required": ["project_id", "events", "agent_id", "record"],
        "title": "AgentDetail"
      },
      "Budget": {
        "properties": {
          "project_id": {"type": "string", "title": "Project Id"},
          "utc_day": {"type": "string", "format": "date", "title": "Utc Day"},
          "provider_calls_reserved": {"type": "integer", "title": "Provider Calls Reserved"},
          "active_runs": {"type": "integer", "title": "Active Runs"},
          "limits": {"anyOf": [{"$ref": "#/components/schemas/JsonObject"}, {"type": "null"}]},
          "consumption": {"anyOf": [{"$ref": "#/components/schemas/JsonObject"}, {"type": "null"}]}
        },
        "type": "object",
        "required": ["project_id", "utc_day", "provider_calls_reserved", "active_runs", "limits", "consumption"],
        "title": "Budget"
      },
      "Error": {
        "properties": {"detail": {"type": "string", "title": "Detail"}},
        "type": "object",
        "required": ["detail"],
        "title": "Error"
      },
      "Event": {
        "properties": {
          "schema_version": {"type": "integer", "const": 1, "title": "Schema Version"},
          "event_id": {"type": "string", "minLength": 1, "title": "Event Id"},
          "timestamp": {"type": "string", "format": "date-time", "title": "Timestamp"},
          "type": {"$ref": "#/components/schemas/EventType"},
          "project_id": {"type": "string", "minLength": 1, "title": "Project Id"},
          "agent_id": {"anyOf": [{"type": "string", "minLength": 1}, {"type": "null"}], "title": "Agent Id"},
          "task_id": {"anyOf": [{"type": "string", "minLength": 1}, {"type": "null"}], "title": "Task Id"},
          "run_id": {"anyOf": [{"type": "string", "minLength": 1}, {"type": "null"}], "title": "Run Id"},
          "correlation_id": {"anyOf": [{"type": "string", "minLength": 1}, {"type": "null"}], "title": "Correlation Id"},
          "source": {"type": "string", "minLength": 1, "title": "Source"},
          "mode": {"type": "string", "enum": ["demo", "replay", "live"], "title": "Mode"},
          "payload": {
            "additionalProperties": {"$ref": "#/components/schemas/JsonValue"},
            "type": "object",
            "title": "Payload"
          },
          "sequence": {"type": "integer", "minimum": 1.0, "title": "Sequence"}
        },
        "additionalProperties": false,
        "type": "object",
        "required": [
          "schema_version",
          "event_id",
          "timestamp",
          "type",
          "project_id",
          "source",
          "mode",
          "payload",
          "sequence"
        ],
        "title": "Event"
      },
      "EventPage": {
        "properties": {
          "events": {"items": {"$ref": "#/components/schemas/Event"}, "type": "array", "title": "Events"},
          "next_cursor": {"type": "integer", "title": "Next Cursor"}
        },
        "type": "object",
        "required": ["events", "next_cursor"],
        "title": "EventPage"
      },
      "EventType": {
        "type": "string",
        "enum": [
          "agent.created",
          "agent.role.changed",
          "agent.status.changed",
          "discussion.started",
          "message.recorded",
          "decision.made",
          "task.proposed",
          "task.claimed",
          "task.state.changed",
          "tool.started",
          "tool.completed",
          "experiment.completed",
          "verification.completed",
          "task.review.completed",
          "integration.completed",
          "budget.updated",
          "run.checkpointed",
          "system.paused",
          "system.resumed",
          "system.degraded"
        ],
        "title": "EventType"
      },
      "Health": {
        "properties": {"status": {"type": "string", "const": "ok", "title": "Status"}},
        "type": "object",
        "required": ["status"],
        "title": "Health"
      },
      "InvalidRequest": {
        "properties": {
          "detail": {"items": {"$ref": "#/components/schemas/ValidationIssue"}, "type": "array", "title": "Detail"}
        },
        "type": "object",
        "required": ["detail"],
        "title": "InvalidRequest"
      },
      "JsonObject": {"additionalProperties": {"$ref": "#/components/schemas/JsonValue"}, "type": "object"},
      "JsonValue": {},
      "Project": {
        "properties": {
          "project_id": {"type": "string", "title": "Project Id"},
          "repo_ref": {"type": "string", "title": "Repo Ref"},
          "goal": {"type": "string", "title": "Goal"},
          "policy_id": {"anyOf": [{"type": "string"}, {"type": "null"}], "title": "Policy Id"},
          "default_branch": {"type": "string", "title": "Default Branch"},
          "state": {"type": "string", "title": "State"}
        },
        "type": "object",
        "required": ["project_id", "repo_ref", "goal", "policy_id", "default_branch", "state"],
        "title": "Project"
      },
      "Run": {
        "properties": {
          "task_id": {"type": "string", "title": "Task Id"},
          "base_sha": {"anyOf": [{"type": "string"}, {"type": "null"}], "title": "Base Sha"},
          "head_sha": {"anyOf": [{"type": "string"}, {"type": "null"}], "title": "Head Sha"},
          "sandbox_ref": {"anyOf": [{"type": "string"}, {"type": "null"}], "title": "Sandbox Ref"},
          "status": {"type": "string", "title": "Status"},
          "cost": {"anyOf": [{"type": "string"}, {"type": "null"}], "title": "Cost"}
        },
        "type": "object",
        "required": ["task_id", "base_sha", "head_sha", "sandbox_ref", "status", "cost"],
        "title": "Run"
      },
      "RunDetail": {
        "properties": {
          "project_id": {"type": "string", "title": "Project Id"},
          "events": {"items": {"$ref": "#/components/schemas/Event"}, "type": "array", "title": "Events"},
          "run_id": {"type": "string", "title": "Run Id"},
          "record": {"anyOf": [{"$ref": "#/components/schemas/Run"}, {"type": "null"}]}
        },
        "type": "object",
        "required": ["project_id", "events", "run_id", "record"],
        "title": "RunDetail"
      },
      "Snapshot": {
        "properties": {
          "project_id": {"type": "string", "title": "Project Id"},
          "sequence": {"type": "integer", "title": "Sequence"},
          "state": {"$ref": "#/components/schemas/State"}
        },
        "type": "object",
        "required": ["project_id", "sequence", "state"],
        "title": "Snapshot"
      },
      "State": {"additionalProperties": {"$ref": "#/components/schemas/JsonValue"}, "type": "object"},
      "Task": {
        "properties": {
          "dependencies": {"items": {"$ref": "#/components/schemas/JsonValue"}, "type": "array", "title": "Dependencies"},
          "assignee": {"anyOf": [{"type": "string"}, {"type": "null"}], "title": "Assignee"},
          "state": {"type": "string", "title": "State"},
          "criteria": {"items": {"$ref": "#/components/schemas/JsonValue"}, "type": "array", "title": "Criteria"},
          "attempts": {"type": "integer", "title": "Attempts"},
          "lease": {"anyOf": [{"$ref": "#/components/schemas/JsonObject"}, {"type": "null"}]}
        },
        "type": "object",
        "required": ["dependencies", "assignee", "state", "criteria", "attempts", "lease"],
        "title": "Task"
      },
      "TaskDetail": {
        "properties": {
          "project_id": {"type": "string", "title": "Project Id"},
          "events": {"items": {"$ref": "#/components/schemas/Event"}, "type": "array", "title": "Events"},
          "task_id": {"type": "string", "title": "Task Id"},
          "record": {"anyOf": [{"$ref": "#/components/schemas/Task"}, {"type": "null"}]}
        },
        "type": "object",
        "required": ["project_id", "events", "task_id", "record"],
        "title": "TaskDetail"
      },
      "ValidationIssue": {
        "properties": {
          "loc": {
            "items": {"anyOf": [{"type": "string"}, {"type": "integer"}]},
            "type": "array",
            "title": "Loc"
          },
          "msg": {"type": "string", "title": "Msg"},
          "type": {"type": "string", "title": "Type"}
        },
        "type": "object",
        "required": ["loc", "msg", "type"],
        "title": "ValidationIssue"
      }
    }
  }
}
```
