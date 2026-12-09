# LangGraph 学习笔记

## 检查点与持久化

LangGraph 通过 checkpointer 在每个 super-step 结束后保存状态快照。
同一个 thread_id 的下次调用会自动载入历史消息，这就是多轮对话记忆的实现方式。
常用后端：SqliteSaver（本地开发）、RedisSaver（生产，要求 Redis Stack，
因为它依赖 RedisJSON 和 RediSearch 两个模块）。

## 中断与人工介入（human-in-the-loop）

在节点内调用 interrupt(payload) 会让图暂停，payload 抛给调用方，
此时状态已经写入检查点。调用方使用 Command(resume=值) 加同一个 thread_id 恢复执行。
关键细节：恢复时该节点会从头重新执行，interrupt() 直接返回恢复值，
所以 interrupt 之前不要放不可重复执行的副作用。

## recursion_limit 熔断

配置里的 recursion_limit 限制图最多执行的 super-step 数，
超过会抛 GraphRecursionError，用来防止 agent 和 tools 节点之间的无限循环。
业务代码要捕获这个异常并返回兜底话术，不能把堆栈直接抛给用户。

## ReAct 与 Function Calling 的关系

ReAct 指"推理-行动-观察"循环范式：模型推理后决定调用工具（Action），
工具结果作为 Observation 回填，模型继续下一轮推理。
文本协议 ReAct 用 prompt 约定 Thought/Action 格式再解析，容易解析失败；
现代实现都用原生 function calling：模型直接返回结构化 tool_calls，稳定且省 token。
LangGraph 的 agent/tools 两节点循环就是 FC 实现的 ReAct。
