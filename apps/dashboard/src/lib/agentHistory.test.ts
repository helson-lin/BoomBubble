import { describe, expect, it } from "vitest";

import {
  buildAgentHistoryMessages,
  findRecoverableAgentPrompt,
} from "@/lib/agentHistory";
import type { AgentRunHistory, AgentSessionMessage } from "@/lib/api";

describe("buildAgentHistoryMessages", () => {
  it("interleaves each run with its turn and preserves failed results", () => {
    const messages: AgentSessionMessage[] = [
      {
        id: "user-1",
        role: "user",
        content: "生成图片",
        sequence: 0,
        status: "completed",
        created_at: "2026-08-09T00:00:00Z",
        completed_at: null,
      },
      {
        id: "assistant-1",
        role: "assistant",
        content: "生成失败",
        sequence: 1,
        status: "completed",
        created_at: "2026-08-09T00:00:02Z",
        completed_at: null,
      },
      {
        id: "user-2",
        role: "user",
        content: "分析原因",
        sequence: 2,
        status: "completed",
        created_at: "2026-08-09T00:00:03Z",
        completed_at: null,
      },
    ];
    const runs = [
      {
        id: "run-1",
        trigger_message_id: "user-1",
        assistant_message_id: "assistant-1",
        execution_mode: "execute",
        status: "failed",
        started_at: "2026-08-09T00:00:01Z",
        media_task_count: 0,
        media_output_count: 0,
        media_cost_unknown: false,
        llm_cost_unknown: false,
        unknown_cost_sources: [],
        events: [
          {
            sequence: 0,
            event_type: "tool.call",
            tool_name: "canvas_run_node",
            input: {},
            output: {},
            created_at: "2026-08-09T00:00:01Z",
          },
          {
            sequence: 1,
            event_type: "tool.result",
            tool_name: "canvas_run_node",
            input: {},
            output: { status: "failed", summary: "供应商失败" },
            created_at: "2026-08-09T00:00:02Z",
          },
        ],
      },
    ] satisfies AgentRunHistory[];

    const history = buildAgentHistoryMessages(messages, runs);

    expect(history.map((item) => item.role)).toEqual([
      "user",
      "trace",
      "assistant",
      "user",
    ]);
    expect(history[1]).toMatchObject({
      status: "failed",
      text: "供应商失败",
    });
  });

  it("closes an unmatched tool call once its run is terminal", () => {
    const messages: AgentSessionMessage[] = [
      {
        id: "user-1",
        role: "user",
        content: "连接节点",
        sequence: 0,
        status: "completed",
        created_at: "2026-08-09T00:00:00Z",
        completed_at: null,
      },
    ];
    const runs = [
      {
        id: "run-1",
        trigger_message_id: "user-1",
        execution_mode: "execute",
        status: "completed",
        started_at: "2026-08-09T00:00:01Z",
        media_task_count: 0,
        media_output_count: 0,
        media_cost_unknown: false,
        llm_cost_unknown: false,
        unknown_cost_sources: [],
        events: [
          {
            sequence: 0,
            event_type: "tool.call",
            tool_name: "canvas_connect",
            input: {},
            output: {},
            created_at: "2026-08-09T00:00:01Z",
          },
        ],
      },
    ] satisfies AgentRunHistory[];

    const history = buildAgentHistoryMessages(messages, runs);

    expect(history[1]).toMatchObject({
      role: "trace",
      status: "skipped",
      text: "本轮已结束，未收到该调用的结果记录",
    });
  });

  it("keeps an unmatched tool call running while its run is active", () => {
    const runs = [
      {
        id: "run-1",
        execution_mode: "execute",
        status: "waiting_task",
        started_at: "2026-08-09T00:00:01Z",
        media_task_count: 1,
        media_output_count: 0,
        media_cost_unknown: true,
        llm_cost_unknown: false,
        unknown_cost_sources: [],
        events: [
          {
            sequence: 0,
            event_type: "tool.call",
            tool_name: "canvas_run_node",
            input: {},
            output: {},
            created_at: "2026-08-09T00:00:01Z",
          },
        ],
      },
    ] satisfies AgentRunHistory[];

    const history = buildAgentHistoryMessages([], runs);

    expect(history[0]).toMatchObject({ role: "trace", status: "running" });
  });
});

describe("findRecoverableAgentPrompt", () => {
  it("restores a pending approval from its source message after a later reply", () => {
    const messages: AgentSessionMessage[] = [
      {
        id: "assistant-approval",
        role: "assistant",
        content: "本节点费率未知，请确认后继续。",
        sequence: 1,
        status: "completed",
        created_at: "2026-08-09T00:00:00Z",
        completed_at: "2026-08-09T00:00:01Z",
        question_options: ["确认并继续生成", "调整方案"],
        pending_approval: {
          id: "approval-media-cost",
          operation: "media_cost",
          target: "image-node",
          revision: 4,
          max_cost_cny: null,
          expires_at: 1_800_000_000,
        },
      },
      {
        id: "assistant-later",
        role: "assistant",
        content: "上一次操作没有完成。",
        sequence: 3,
        status: "failed",
        created_at: "2026-08-09T00:00:02Z",
        completed_at: "2026-08-09T00:00:03Z",
      },
    ];

    const prompt = findRecoverableAgentPrompt(messages);

    expect(prompt?.message.id).toBe("assistant-approval");
    expect(prompt?.pendingApproval?.id).toBe("approval-media-cost");
    expect(prompt?.questionOptions).toEqual([
      "确认并继续生成",
      "调整方案",
    ]);
  });
});
