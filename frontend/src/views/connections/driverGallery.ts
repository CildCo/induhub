/**
 * Connection gallery presets.
 *
 * A card only prefills the existing driver-registration form; it does not
 * create a second driver system. Each manifest mirrors the shipped
 * drivers/<protocol>/driver.yaml contract and stays editable before
 * registration.
 */
export interface DriverFormPreset {
  manifest: Record<string, unknown>;
  checksum: string;
}

export interface DriverGalleryEntry extends DriverFormPreset {
  key: string;
  name: string;
  protocolLabel: string;
  description: string;
}

export const DRIVER_GALLERY: DriverGalleryEntry[] = [
  {
    key: "http-pull",
    name: "HTTP Pull",
    protocolLabel: "HTTP / HTTPS",
    description: "按固定周期拉取 HTTP JSON 接口，适合第三方平台与网关数据。",
    checksum: "",
    manifest: {
      code: "http-pull",
      name: "HTTP Pull",
      version: "1.0.0",
      protocol: "http",
      config_schema: {
        type: "object",
        required: ["url", "device_code"],
        properties: {
          url: { type: "string", description: "JSON 接口地址" },
          interval: { type: "integer", default: 60, minimum: 1 },
          device_code: { type: "string" },
          headers: { type: "object", description: "附加请求头" },
        },
      },
      capabilities: ["poll", "read"],
      resources: { cpu: "100m", memory: "128Mi" },
    },
  },
  {
    key: "mqtt-bridge",
    name: "MQTT 桥接",
    protocolLabel: "MQTT",
    description: "订阅外部 MQTT 主题并转发到平台，适合已有消息总线的现场。",
    checksum: "",
    manifest: {
      code: "mqtt-bridge",
      name: "MQTT Bridge",
      version: "1.0.0",
      protocol: "mqtt",
      config_schema: {
        type: "object",
        required: ["broker_url", "topic", "device_code"],
        properties: {
          broker_url: { type: "string", description: "外部 Broker 地址" },
          topic: { type: "string", description: "订阅主题" },
          username: { type: "string" },
          password: { type: "string" },
          qos: { type: "integer", default: 0, minimum: 0, maximum: 2 },
          device_code: { type: "string" },
        },
      },
      capabilities: ["subscribe", "read"],
      resources: { cpu: "100m", memory: "128Mi" },
    },
  },
  {
    key: "modbus-tcp",
    name: "Modbus TCP",
    protocolLabel: "Modbus TCP",
    description: "轮询 PLC 与仪表寄存器，适合车间设备和能耗表计。",
    checksum: "",
    manifest: {
      code: "modbus-tcp",
      name: "Modbus TCP",
      version: "1.0.0",
      protocol: "modbus-tcp",
      config_schema: {
        type: "object",
        required: ["host", "device_code"],
        properties: {
          host: { type: "string" },
          port: { type: "integer", default: 502, minimum: 1, maximum: 65535 },
          unit_id: { type: "integer", default: 1, minimum: 0, maximum: 247 },
          start_address: { type: "integer", default: 0, minimum: 0, maximum: 65535 },
          quantity: { type: "integer", default: 2, minimum: 1, maximum: 125 },
          interval: { type: "integer", default: 60, minimum: 1 },
          device_code: { type: "string" },
          byte_order: { type: "string", default: "big", enum: ["big", "little"] },
        },
      },
      capabilities: ["poll", "read"],
      resources: { cpu: "100m", memory: "128Mi" },
    },
  },
  {
    key: "opcua",
    name: "OPC UA",
    protocolLabel: "OPC UA",
    description: "读取 OPC UA 节点，适合 SCADA 与产线控制系统。",
    checksum: "",
    manifest: {
      code: "opcua",
      name: "OPC UA",
      version: "1.0.0",
      protocol: "opcua",
      config_schema: {
        type: "object",
        required: ["endpoint", "device_code", "node_ids"],
        properties: {
          endpoint: {
            type: "string",
            description: "OPC UA endpoint URL，例如 opc.tcp://host:4840",
          },
          security_policy: {
            type: "string",
            default: "None",
            enum: ["None"],
            description: "当前版本仅支持 SecurityPolicy None",
          },
          security_mode: {
            type: "string",
            default: "None",
            enum: ["None"],
            description: "当前版本仅支持 SecurityMode None（匿名）",
          },
          interval: { type: "integer", default: 60, minimum: 1 },
          device_code: { type: "string" },
          node_ids: {
            type: "array",
            minItems: 1,
            items: {
              type: "object",
              required: ["point", "nodeId", "datatype"],
              properties: {
                point: { type: "string" },
                nodeId: { type: "string" },
                datatype: { type: "string" },
              },
            },
            description: "节点映射：[{point, nodeId, datatype}]",
          },
        },
      },
      capabilities: ["poll", "read"],
      resources: { cpu: "100m", memory: "128Mi" },
    },
  },
];
