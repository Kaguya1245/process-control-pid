# 基于单回路流量的积分分离 PID 实时控制系统

本项目是过程控制课程设计的 Python/Qt 上位机程序，面向 E+H 过程控制设备和西门子 Smart S7-200 PLC。程序包含仿真模式和实机模式，便于无设备时调试界面与控制算法。

## 功能

- Qt 可交互界面，优先使用 PySide6，当前环境不可用时自动回退到 PyQt5。
- 单回路流量积分分离 PID 控制。
- 手动/自动无扰切换，手动模式支持阀门开度滑块和数值输入双向同步。
- SP、PV、OUT 实时曲线。
- PID、采样周期、输出限幅、报警限值在线修改。
- VD42 流量 4-20mA 到工程量换算，默认 0-33.33 L/min。
- VD50 液位 4-20mA 到工程量换算，默认 0-50 cm，工艺页动态显示水箱液位。
- 流量/液位换算量程可在参数页修改并持久化保存到 `config/default_config.yaml`。
- 通信报警、PV 上下限报警、输出限幅报警。
- CSV 数据记录。
- E+H 设备 PLC 地址配置化。

## 运行

```powershell
cd E:\Pycode\过控课设\process_control_pid
pip install -r requirements.txt
python main.py
```

默认使用仿真模式。实机调试前，编辑 `config/default_config.yaml`：

```yaml
device:
  mode: plc
```

并确认电脑网卡 IP 为 `192.168.2.100`，PLC IP 为 `192.168.2.1`，端口为 `102`。

## 现场确认项

当前程序按现场确认的 E+H 设备地址读取：

```yaml
registers:
  flow_vd_offset: 42
  level_vd_offset: 50
  output_vd_offset: 708
```

其中 `VD42` 和 `VD50` 均为 4-20mA 原始采集值，程序按参数页配置的量程进行线性插值换算。

换算公式：

```text
工程值 = 量程下限 + (原始mA - 4) / 16 * (量程上限 - 量程下限)
```

## 测试

```powershell
python -m unittest discover -s tests
```
