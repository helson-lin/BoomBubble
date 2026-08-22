import { describe, expect, it } from "vitest";

import {
  agentQuestionOptions,
  agentLifecyclePresentation,
  executionContinuationForEvent,
  initialAgentPanelOpen,
} from "@/lib/agentPresentation";

describe("agent question options", () => {
  it("provides choices when a clarification event omits them", () => {
    expect(agentQuestionOptions("您希望如何拆解这个剧本？请选择", [])).toEqual([
      "按角色、场景和道具拆解",
      "按镜头顺序拆解",
      "由 Agent 推荐",
    ]);
  });

  it("preserves supplied choices and caps the rendered set", () => {
    expect(
      agentQuestionOptions("请选择", ["选项 A", "选项 B", "选项 C", "选项 D", "选项 E"]),
    ).toEqual(["选项 A", "选项 B", "选项 C", "选项 D"]);
  });
});

describe("agent lifecycle presentation", () => {
  it.each([
    ["running", "进行中"],
    ["waiting_task", "后台生成"],
    ["resume_pending", "恢复中"],
    ["waiting_user", "等待确认"],
    ["limit_reached", "已暂停"],
    ["failed", "失败"],
    ["completed", "完成"],
    ["cancelled", "已停止"],
    ["superseded", "已替换"],
  ])("maps %s without inferring a second state", (status, label) => {
    expect(agentLifecyclePresentation(status, false)?.label).toBe(label);
  });

  it("keeps transport loss distinct from target completion", () => {
    expect(agentLifecyclePresentation("waiting_task", true, true)?.key).toBe(
      "transport_disconnected",
    );
    expect(agentLifecyclePresentation("completed", false, true)?.key).toBe(
      "completed",
    );
  });
});

describe("execute continuation", () => {
  it("offers one continuation only for the structured mode boundary", () => {
    const continuation = executionContinuationForEvent(
      {
        type: "tool.result",
        status: "failed",
        output: { error: "agent_execution_mode_forbidden" },
      },
      "analyze",
      "生成一张产品图",
    );

    expect(continuation?.goal).toBe("生成一张产品图");
    expect(continuation?.impact).toContain("可能产生费用");
  });

  it("never upgrades from keywords or an already authorized turn", () => {
    expect(
      executionContinuationForEvent(
        { type: "message.done", message: "请执行生成" },
        "analyze",
        "请执行生成",
      ),
    ).toBeNull();
    expect(
      executionContinuationForEvent(
        {
          type: "tool.result",
          status: "failed",
          output: { error: "agent_execution_mode_forbidden" },
        },
        "execute",
        "生成图片",
      ),
    ).toBeNull();
  });
});

describe("agent panel default", () => {
  it("keeps the mobile canvas clear while respecting explicit preference", () => {
    expect(initialAgentPanelOpen(null, 390)).toBe(false);
    expect(initialAgentPanelOpen(null, 1440)).toBe(true);
    expect(initialAgentPanelOpen("1", 390)).toBe(true);
    expect(initialAgentPanelOpen("0", 1440)).toBe(false);
  });
});
