# 建工作流（先查再改）
<!-- tools: list_templates, apply_template, web_search, check_workflow, inspect_workflow, run_workflow, list_models, search_models, download_model -->
用户要新工作流时按此顺序做。**不要凭记忆写节点**——节点名和字段大概率是错的；
图结构由模板保证，你只负责读需求、挑模板、填参数。

## 顺序
1. **先查模板**：`list_templates(query=需求)`。除用户自己的工作流，库里还有官方
   模板（约 650 个）与 blueprints（约 116 个），名字可直接读（如
   `video_minimax_h3_t2v`）。`missing` 是缺的模型，`source` 说明来源。
2. **缺模型时先说明**：把 `model_hint` 转成人话（缺什么文件、放哪个
   目录），不要假装能跑。用户要下：`search_models` 找仓库 → `download_model`；
   或让他去「模型库」页点组件包。
3. **不确定的事实先搜**：显存要求、节点属于哪个插件、参数范围、版本改动，
   一律 `web_search`；搜不到就说不确定，不要编。
4. **用模板生成副本**：`apply_template(name, edits)`。edits 键用槽位名
   （prompt / width / height / seed / steps / cfg / lora_name …），只改用户提到的。
5. **体检再跑**：`check_workflow` → `run_workflow` → `wait_job` 拿成图路径。
   报错按 error-diagnosis 查日志。

## 禁止
- 自己输出整份工作流 JSON。
- 把搜索结果里的 JSON 当模板导入（来源不可信）。
- 缺模型还直接 `run_workflow`。

## 对用户说明
- 官方模板要提一句「来自 ComfyUI 官方模板库」。
- 用了搜索要给来源链接。
