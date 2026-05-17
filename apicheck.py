#!/usr/bin/env python3
import json
import argparse
import sys
import re
from collections import defaultdict


RULE_CONFIG = {
    "interface_summary": {"weight": 10, "description": "接口缺少summary"},
    "interface_description": {"weight": 10, "description": "接口缺少description"},
    "parameter_description": {"weight": 5, "description": "参数缺少description"},
    "response_200": {"weight": 10, "description": "缺少200响应"},
    "response_4xx": {"weight": 10, "description": "缺少4xx错误响应"},
    "schema_type": {"weight": 5, "description": "Schema字段缺少type"},
    "schema_description": {"weight": 5, "description": "Schema字段缺少description"},
    "operation_id": {"weight": 10, "description": "缺少operationId"},
    "operation_id_unique": {"weight": 10, "description": "operationId不唯一"},
    "example_exists": {"weight": 8, "description": "缺少example"},
    "example_type": {"weight": 7, "description": "example类型与Schema不一致"},
}


def get_grade(score):
    if score >= 90:
        return "A"
    elif score >= 75:
        return "B"
    elif score >= 60:
        return "C"
    else:
        return "D"


def get_score_color(score):
    if score >= 90:
        return "\033[92m"
    elif score >= 75:
        return "\033[93m"
    elif score >= 60:
        return "\033[91m"
    else:
        return "\033[91m"


class OpenAPIChecker:
    def __init__(self, spec_data):
        self.spec = spec_data
        self.violations = []
        self.operation_ids_lower = {}
        self.interface_scores = {}
        self.fixed_spec = json.loads(json.dumps(spec_data))

    def add_violation(self, rule, path, method, location, suggestion, fixable=False):
        self.violations.append({
            "rule": rule,
            "path": path,
            "method": method.upper() if method else "",
            "location": location,
            "suggestion": suggestion,
            "fixable": fixable,
            "weight": RULE_CONFIG[rule]["weight"]
        })

    def check_interface_summary(self, path, method, operation):
        if "summary" not in operation or not operation["summary"].strip():
            self.add_violation(
                "interface_summary", path, method,
                f"{method.upper()} {path}",
                f"为接口添加summary字段，简要描述接口功能"
            )

    def check_interface_description(self, path, method, operation):
        if "description" not in operation or not operation["description"].strip():
            self.add_violation(
                "interface_description", path, method,
                f"{method.upper()} {path}",
                f"为接口添加description字段，详细描述接口用途、行为和注意事项"
            )

    def check_operation_id(self, path, method, operation):
        if "operationId" not in operation or not operation["operationId"].strip():
            generated_id = self.generate_operation_id(path, method)
            self.add_violation(
                "operation_id", path, method,
                f"{method.upper()} {path}",
                f"添加operationId字段，建议使用: {generated_id}",
                fixable=True
            )
        else:
            op_id = operation["operationId"]
            op_id_lower = op_id.lower()
            if op_id_lower in self.operation_ids_lower:
                existing_id = self.operation_ids_lower[op_id_lower]
                self.add_violation(
                    "operation_id_unique", path, method,
                    f"{method.upper()} {path} -> operationId: {op_id}",
                    f"operationId '{op_id}'与已存在的'{existing_id}'大小写不敏感重复，请修改为唯一值"
                )
            else:
                self.operation_ids_lower[op_id_lower] = op_id

    def generate_operation_id(self, path, method):
        path_parts = re.findall(r'[a-zA-Z0-9]+', path)
        filtered = [p for p in path_parts if not p.startswith('{')]
        return method.lower() + ''.join(p.capitalize() for p in filtered)

    def check_parameters(self, path, method, parameters):
        if not parameters:
            return
        for param in parameters:
            param_name = param.get("name", "unknown")
            param_in = param.get("in", "unknown")
            location = f"{method.upper()} {path} -> 参数[{param_in}]{param_name}"
            if "description" not in param or not param["description"].strip():
                self.add_violation(
                    "parameter_description", path, method,
                    location,
                    f"为参数 '{param_name}' 添加description字段，描述参数用途"
                )
            self.check_parameter_schema(path, method, param, location)

    def check_parameter_schema(self, path, method, param, location):
        if "schema" in param:
            self.check_schema(path, method, param["schema"], f"{location} -> schema")

    def check_schema(self, path, method, schema, location_prefix):
        if not isinstance(schema, dict):
            return

        if "type" not in schema:
            self.add_violation(
                "schema_type", path, method,
                location_prefix,
                f"为Schema添加type字段（如: string, number, integer, boolean, array, object）"
            )

        if "description" not in schema or not schema["description"].strip():
            self.add_violation(
                "schema_description", path, method,
                location_prefix,
                f"为Schema添加description字段，描述字段含义"
            )

        if "example" in schema:
            self.check_example_type(path, method, schema, location_prefix)
        else:
            self.add_violation(
                "example_exists", path, method,
                location_prefix,
                f"为Schema添加example字段，提供字段示例值"
            )

        if schema.get("type") == "object" and "properties" in schema:
            for prop_name, prop_schema in schema["properties"].items():
                self.check_schema(
                    path, method, prop_schema,
                    f"{location_prefix} -> properties.{prop_name}"
                )

        if schema.get("type") == "array" and "items" in schema:
            self.check_schema(
                path, method, schema["items"],
                f"{location_prefix} -> items"
            )

    def check_example_type(self, path, method, schema, location):
        example = schema.get("example")
        expected_type = schema.get("type")
        if not expected_type:
            return

        type_matches = {
            "string": lambda x: isinstance(x, str),
            "number": lambda x: isinstance(x, (int, float)) and not isinstance(x, bool),
            "integer": lambda x: isinstance(x, int) and not isinstance(x, bool),
            "boolean": lambda x: isinstance(x, bool),
            "array": lambda x: isinstance(x, list),
            "object": lambda x: isinstance(x, dict),
        }

        checker = type_matches.get(expected_type)
        if checker and not checker(example):
            self.add_violation(
                "example_type", path, method,
                f"{location} -> example",
                f"example类型应为{expected_type}，当前类型为{type(example).__name__}"
            )
            return

        if expected_type == "object" and isinstance(example, dict) and "properties" in schema:
            for prop_name, prop_schema in schema["properties"].items():
                if prop_name in example:
                    prop_expected_type = prop_schema.get("type")
                    if prop_expected_type:
                        prop_example = example[prop_name]
                        prop_checker = type_matches.get(prop_expected_type)
                        if prop_checker and not prop_checker(prop_example):
                            self.add_violation(
                                "example_type", path, method,
                                f"{location} -> example.{prop_name}",
                                f"字段'{prop_name}'的example类型应为{prop_expected_type}，当前类型为{type(prop_example).__name__}"
                            )
                        elif prop_expected_type == "object" and isinstance(prop_example, dict) and "properties" in prop_schema:
                            self._check_nested_example_type(path, method, prop_schema, prop_example, f"{location} -> example.{prop_name}")
                        elif prop_expected_type == "array" and isinstance(prop_example, list) and "items" in prop_schema:
                            for idx, item in enumerate(prop_example):
                                item_type = prop_schema["items"].get("type")
                                if item_type:
                                    item_checker = type_matches.get(item_type)
                                    if item_checker and not item_checker(item):
                                        self.add_violation(
                                            "example_type", path, method,
                                            f"{location} -> example.{prop_name}[{idx}]",
                                            f"数组元素类型应为{item_type}，当前类型为{type(item).__name__}"
                                        )
                                    elif item_type == "object" and isinstance(item, dict) and "properties" in prop_schema["items"]:
                                        self._check_nested_example_type(path, method, prop_schema["items"], item, f"{location} -> example.{prop_name}[{idx}]")

    def _check_nested_example_type(self, path, method, schema, example, location):
        if not isinstance(example, dict) or "properties" not in schema:
            return
        type_matches = {
            "string": lambda x: isinstance(x, str),
            "number": lambda x: isinstance(x, (int, float)) and not isinstance(x, bool),
            "integer": lambda x: isinstance(x, int) and not isinstance(x, bool),
            "boolean": lambda x: isinstance(x, bool),
            "array": lambda x: isinstance(x, list),
            "object": lambda x: isinstance(x, dict),
        }
        for prop_name, prop_schema in schema["properties"].items():
            if prop_name in example:
                prop_expected_type = prop_schema.get("type")
                if prop_expected_type:
                    prop_example = example[prop_name]
                    prop_checker = type_matches.get(prop_expected_type)
                    if prop_checker and not prop_checker(prop_example):
                        self.add_violation(
                            "example_type", path, method,
                            f"{location}.{prop_name}",
                            f"字段'{prop_name}'的example类型应为{prop_expected_type}，当前类型为{type(prop_example).__name__}"
                        )
                    elif prop_expected_type == "object" and isinstance(prop_example, dict) and "properties" in prop_schema:
                        self._check_nested_example_type(path, method, prop_schema, prop_example, f"{location}.{prop_name}")
                    elif prop_expected_type == "array" and isinstance(prop_example, list) and "items" in prop_schema:
                        for idx, item in enumerate(prop_example):
                            item_type = prop_schema["items"].get("type")
                            if item_type:
                                item_checker = type_matches.get(item_type)
                                if item_checker and not item_checker(item):
                                    self.add_violation(
                                        "example_type", path, method,
                                        f"{location}.{prop_name}[{idx}]",
                                        f"数组元素类型应为{item_type}，当前类型为{type(item).__name__}"
                                    )
                                elif item_type == "object" and isinstance(item, dict) and "properties" in prop_schema["items"]:
                                    self._check_nested_example_type(path, method, prop_schema["items"], item, f"{location}.{prop_name}[{idx}]")

    def check_responses(self, path, method, responses):
        if not responses:
            self.add_violation(
                "response_200", path, method,
                f"{method.upper()} {path}",
                f"添加200成功响应定义"
            )
            self.add_violation(
                "response_4xx", path, method,
                f"{method.upper()} {path}",
                f"添加4xx错误响应定义（如400, 401, 403, 404）"
            )
            return

        has_200 = "200" in responses
        has_4xx = any(code.startswith("4") for code in responses.keys())

        if not has_200:
            self.add_violation(
                "response_200", path, method,
                f"{method.upper()} {path}",
                f"添加200成功响应定义"
            )

        if not has_4xx:
            self.add_violation(
                "response_4xx", path, method,
                f"{method.upper()} {path}",
                f"添加4xx错误响应定义（如400, 401, 403, 404）"
            )

        for status_code, response in responses.items():
            if isinstance(response, dict) and "content" in response:
                for content_type, content_def in response["content"].items():
                    if isinstance(content_def, dict) and "schema" in content_def:
                        self.check_schema(
                            path, method, content_def["schema"],
                            f"{method.upper()} {path} -> 响应[{status_code}].{content_type}.schema"
                        )

    def calculate_interface_score(self, path, method):
        interface_violations = [
            v for v in self.violations
            if v["path"] == path and v["method"] == method.upper()
        ]
        total_deducted = sum(v["weight"] for v in interface_violations)
        score = max(0, 100 - total_deducted)
        return score, len(interface_violations)

    def check(self):
        paths = self.spec.get("paths", {})
        valid_methods = {"get", "post", "put", "delete", "patch", "options", "head"}

        for path, path_item in paths.items():
            if not isinstance(path_item, dict):
                continue
            for method, operation in path_item.items():
                if method not in valid_methods or not isinstance(operation, dict):
                    continue

                self.check_interface_summary(path, method, operation)
                self.check_interface_description(path, method, operation)
                self.check_operation_id(path, method, operation)

                parameters = operation.get("parameters", [])
                self.check_parameters(path, method, parameters)

                request_body = operation.get("requestBody")
                if isinstance(request_body, dict) and "content" in request_body:
                    for content_type, content_def in request_body["content"].items():
                        if isinstance(content_def, dict) and "schema" in content_def:
                            self.check_schema(
                                path, method, content_def["schema"],
                                f"{method.upper()} {path} -> requestBody.{content_type}.schema"
                            )

                responses = operation.get("responses", {})
                self.check_responses(path, method, responses)

                score, violation_count = self.calculate_interface_score(path, method)
                self.interface_scores[f"{method.upper()} {path}"] = {
                    "score": score,
                    "violation_count": violation_count,
                    "path": path,
                    "method": method.upper()
                }

        total_weight = sum(c["weight"] for c in RULE_CONFIG.values())
        total_deducted = sum(v["weight"] for v in self.violations)
        overall_score = max(0, 100 - total_deducted)

        return {
            "overall_score": overall_score,
            "grade": get_grade(overall_score),
            "violations": self.violations,
            "interface_scores": self.interface_scores,
            "total_violations": len(self.violations)
        }

    def fix(self):
        paths = self.fixed_spec.get("paths", {})
        used_ids_lower = set()
        valid_methods = {"get", "post", "put", "delete", "patch", "options", "head"}

        for path, path_item in paths.items():
            if not isinstance(path_item, dict):
                continue
            for method, operation in path_item.items():
                if method not in valid_methods or not isinstance(operation, dict):
                    continue

                if "operationId" not in operation or not operation["operationId"].strip():
                    base_id = self.generate_operation_id(path, method)
                    new_id = base_id
                    counter = 2
                    while new_id.lower() in used_ids_lower:
                        new_id = f"{base_id}{counter}"
                        counter += 1
                    operation["operationId"] = new_id
                    used_ids_lower.add(new_id.lower())
                else:
                    op_id = operation["operationId"]
                    op_id_lower = op_id.lower()
                    if op_id_lower in used_ids_lower:
                        base_id = self.generate_operation_id(path, method)
                        new_id = base_id
                        counter = 2
                        while new_id.lower() in used_ids_lower:
                            new_id = f"{base_id}{counter}"
                            counter += 1
                        operation["operationId"] = new_id
                        used_ids_lower.add(new_id.lower())
                    else:
                        used_ids_lower.add(op_id_lower)

        return self.fixed_spec


def print_report(result, spec_path):
    print("\n" + "=" * 80)
    print("  API文档质量检查报告")
    print("=" * 80)
    print(f"\n  检查文件: {spec_path}")
    print(f"  OpenAPI版本: {result.get('openapi_version', '3.0.x')}")
    print(f"  接口总数: {len(result['interface_scores'])}")
    print(f"  违规总数: {result['total_violations']}")

    score_color = get_score_color(result['overall_score'])
    print(f"\n  总体质量得分: {score_color}{result['overall_score']}分 / 100分\033[0m")
    print(f"  质量等级: {score_color}[{result['grade']}]\033[0m")

    grade_desc = {
        "A": "优秀 - API文档质量很高，非常规范",
        "B": "良好 - API文档质量较好，有少量改进空间",
        "C": "合格 - API文档基本可用，但需要改进",
        "D": "不合格 - API文档质量较差，需要重点改进"
    }
    print(f"  评价: {grade_desc[result['grade']]}")

    print("\n" + "-" * 80)
    print("  违规详情")
    print("-" * 80)

    if not result["violations"]:
        print("\n  无违规项，文档质量非常好！")
    else:
        for i, v in enumerate(result["violations"], 1):
            fix_tag = " [可自动修复]" if v["fixable"] else ""
            print(f"\n  [{i}] 规则: {v['rule']} (扣{v['weight']}分){fix_tag}")
            print(f"      位置: {v['location']}")
            print(f"      问题: {RULE_CONFIG[v['rule']]['description']}")
            print(f"      建议: {v['suggestion']}")

    print("\n" + "-" * 80)
    print("  接口得分排行")
    print("-" * 80)

    sorted_interfaces = sorted(
        result["interface_scores"].values(),
        key=lambda x: x["score"],
        reverse=True
    )

    for i, iface in enumerate(sorted_interfaces, 1):
        score_color = get_score_color(iface['score'])
        print(f"  {i:2d}. {iface['method']:7s} {iface['path']:50s} {score_color}{iface['score']:3d}分\033[0m ({iface['violation_count']}个违规)")

    print("\n" + "-" * 80)
    print("  最差的5个接口 (需优先改进)")
    print("-" * 80)

    worst_interfaces = sorted(
        result["interface_scores"].values(),
        key=lambda x: x["score"]
    )[:5]

    for i, iface in enumerate(worst_interfaces, 1):
        score_color = get_score_color(iface['score'])
        print(f"  {i}. {iface['method']} {iface['path']} - {score_color}{iface['score']}分\033[0m ({iface['violation_count']}个违规)")

    print("\n" + "=" * 80)


def main():
    parser = argparse.ArgumentParser(description="OpenAPI 3.0 文档质量检查工具")
    parser.add_argument("--spec", required=True, help="OpenAPI JSON文件路径")
    parser.add_argument("--fix", action="store_true", help="自动修复可修复的问题")
    parser.add_argument("--output", help="修复后文件的输出路径（默认: fixed_<原文件名>）")
    args = parser.parse_args()

    try:
        with open(args.spec, "r", encoding="utf-8") as f:
            spec_data = json.load(f)
    except FileNotFoundError:
        print(f"错误: 找不到文件 '{args.spec}'")
        sys.exit(1)
    except json.JSONDecodeError as e:
        print(f"错误: JSON解析失败 - {e}")
        sys.exit(1)

    openapi_version = spec_data.get("openapi", "")
    if not openapi_version.startswith("3."):
        print(f"警告: 检测到OpenAPI版本为 {openapi_version}，本工具主要针对3.0.x版本")

    checker = OpenAPIChecker(spec_data)
    result = checker.check()
    result["openapi_version"] = openapi_version

    print_report(result, args.spec)

    if args.fix:
        fixed_spec = checker.fix()
        output_path = args.output or f"fixed_{args.spec.split('/')[-1]}"

        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(fixed_spec, f, indent=2, ensure_ascii=False)

        print(f"\n  已生成修复后的文件: {output_path}")

        fixable_count = sum(1 for v in result["violations"] if v["fixable"])
        if fixable_count > 0:
            print(f"  自动修复了 {fixable_count} 个问题（operationId相关）")
        else:
            print("  没有可自动修复的问题")

    if result["overall_score"] < 60:
        sys.exit(1)


if __name__ == "__main__":
    main()
