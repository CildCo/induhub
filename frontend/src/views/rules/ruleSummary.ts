import type { RulePayload } from "../../api/rules";

const OP_LABELS: Record<string, string> = {
  eq: "=",
  ne: "≠",
  gt: ">",
  gte: "≥",
  lt: "<",
  lte: "≤",
  exists: "存在",
  in: "属于",
  contains: "包含",
};

export function describeRulePayload(rule: RulePayload): string {
  const triggerParts: string[] = [];
  if (rule.trigger.point_code) triggerParts.push(`点位 ${rule.trigger.point_code}`);
  if (rule.trigger.event_key) triggerParts.push(`事件 ${rule.trigger.event_key}`);
  if (rule.trigger.service) triggerParts.push(`服务 ${rule.trigger.service}`);
  if (rule.trigger.device_ids.length) {
    triggerParts.push(`指定 ${rule.trigger.device_ids.length} 台设备`);
  }
  if (rule.trigger.group_id != null) triggerParts.push(`分组 #${rule.trigger.group_id}`);
  if (rule.trigger.tag_key || rule.trigger.tag_value) {
    triggerParts.push(
      `标签 ${rule.trigger.tag_key ?? "标签"}=${rule.trigger.tag_value ?? ""}`,
    );
  }
  const trigger = triggerParts.join("、") || "任意遥测";

  const conditions = rule.condition.conditions.map((item) => {
    const op = OP_LABELS[item.op] ?? item.op;
    const value =
      item.value !== null && typeof item.value === "object"
        ? JSON.stringify(item.value)
        : String(item.value);
    return item.op === "exists"
      ? `${item.field} ${op}`
      : `${item.field} ${op} ${value}`;
  });
  const joiner = rule.condition.logic === "all" ? " 且 " : " 或 ";
  const condition = conditions.join(joiner) || "无条件";

  const actions = rule.actions
    .map((action) => {
      if (action.type === "alarm") {
        const severity = { critical: "严重", warning: "警告", info: "提示" }[
          action.severity
        ];
        return `生成${severity}告警「${action.message}」`;
      }
      return `通知 ${action.channel_ids.length} 个渠道`;
    })
    .join("; ");

  return `当 ${trigger} 满足 ${condition} 时, ${actions || "不执行动作"}。`;
}
