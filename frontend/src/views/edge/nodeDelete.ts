import type { EdgeNode } from "../../api/edge";

/**
 * One confirmation text for both delete entry points (detail header and list
 * row). Deleting a node also drops its task and log history on the server, so
 * the copy must always make that explicit and match exactly.
 */
export function edgeNodeDeleteMessage(node: Pick<EdgeNode, "name">): string {
  return `删除节点「${node.name}」？该节点的任务记录和日志会一并删除，删除后无法恢复。`;
}
