"""ORION Autonomous Security Scanning Engine & Vulnerability Intelligence.

Provides comprehensive static application security testing (SAST), software composition
analysis (SCA), secret detection with mandatory sanitization, GitHub Actions workflow
security analysis, stable fingerprinting, deduplication, and AI remediation assessment.
"""

from __future__ import annotations

import ast
import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

logger = logging.getLogger(__name__)
_WIN_SUBPROCESS_KWARGS: dict[str, Any] = (
    {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)} if os.name == "nt" else {}
)


# ---------------------------------------------------------------------------
# Data Structures
# ---------------------------------------------------------------------------


@dataclass
class FindingRecord:
    category: str  # "sast", "sca", "secret", "workflow", "config"
    scanner: str  # "semgrep", "bandit", "osv", "gitleaks", "workflow_analyzer", etc.
    rule_id: str
    title: str
    description: str
    severity: str  # "critical", "high", "medium", "low", "info"
    confidence: str  # "high", "medium", "low"
    file_path: str
    line_start: int | None = None
    line_end: int | None = None
    sanitized_evidence: str = ""
    remediation_guidance: str = ""
    cwe: str | None = None
    cve: str | None = None
    ai_explanation: str | None = None
    ai_proposed_patch: str | None = None
    github_alert_id: str | None = None
    github_alert_url: str | None = None

    def compute_fingerprint(self, repo_id: str) -> str:
        """Computes a deterministic, stable fingerprint for alert deduplication."""
        # Normalize file path and context key
        norm_path = self.file_path.replace("\\", "/").strip("/")
        context_key = self.cve or self.cwe or self.rule_id
        # Use normalized line grouping or rule identifier so minor edits don't duplicate
        raw = f"{repo_id}:{self.category}:{self.scanner}:{context_key}:{norm_path}:{self.line_start or 0}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Secret Detection & Mandatory Sanitization (Never expose raw secrets!)
# ---------------------------------------------------------------------------

SECRET_PATTERNS: list[tuple[str, re.Pattern[str], str]] = [
    (
        "GitHub Personal Access Token",
        re.compile(r"ghp_[A-Za-z0-9_]{36,}"),
        "CWE-798",
    ),
    (
        "GitHub Fine-Grained Token",
        re.compile(r"github_pat_[A-Za-z0-9_]{82}"),
        "CWE-798",
    ),
    (
        "GitHub OAuth/App Token",
        re.compile(r"(gho|ghu|ghs|ghr)_[A-Za-z0-9_]{36,}"),
        "CWE-798",
    ),
    (
        "AWS Access Key ID",
        re.compile(r"\b(AKIA|ABIA|ACCA|ASIA)[0-9A-Z]{16}\b"),
        "CWE-798",
    ),
    (
        "AWS Secret Access Key",
        re.compile(r"(?i)aws_?(?:secret_)?(?:access_)?key\s*[:=]\s*['\"][A-Za-z0-9/+=]{40}['\"]"),
        "CWE-798",
    ),
    (
        "Private RSA/SSH Key",
        re.compile(r"-----BEGIN (?:(?:RSA|DSA|EC|OPENSSH|ENCRYPTED) )?PRIVATE KEY-----"),
        "CWE-312",
    ),
    (
        "Slack Webhook URL",
        re.compile(r"https://hooks\.slack\.com/services/T[a-zA-Z0-9_]+/B[a-zA-Z0-9_]+/[a-zA-Z0-9_]+"),
        "CWE-798",
    ),
    (
        "Database Connection String with Password",
        re.compile(r"(?:postgres|postgresql|mysql|mongodb|redis)://[^:]+:([^@]+)@"),
        "CWE-256",
    ),
    (
        "Generic API Key / Secret Token",
        re.compile(r"(?i)(?:api_key|apikey|secret_key|client_secret|auth_token)\s*[:=]\s*['\"][A-Za-z0-9_\-]{24,}['\"]"),
        "CWE-798",
    ),
]


def sanitize_secret_text(text: str) -> str:
    """Replaces raw credentials, tokens, and keys with masked asterisks.

    MANDATORY RULE: Never reproduce raw secrets in the dashboard, reports, logs, or AI context.
    """
    sanitized = text

    # Redact GitHub tokens
    sanitized = re.sub(r"(ghp_|gho_|ghu_|ghs_|ghr_)[A-Za-z0-9_]{30,}", r"\1****************************", sanitized)
    sanitized = re.sub(r"(github_pat_)[A-Za-z0-9_]{70,}", r"\1************************************************************", sanitized)

    # Redact AWS keys
    sanitized = re.sub(r"\b(AKIA|ABIA|ACCA|ASIA)[0-9A-Z]{16}\b", r"\1****************", sanitized)
    sanitized = re.sub(
        r"(aws_?(?:secret_)?(?:access_)?key\s*[:=]\s*['\"])[A-Za-z0-9/+=]{40}(['\"])",
        r"\1****************************************\2",
        sanitized,
        flags=re.IGNORECASE,
    )

    # Redact DB passwords in URIs
    sanitized = re.sub(
        r"((?:postgres|postgresql|mysql|mongodb|redis)://[^:]+:)[^@]+(@)",
        r"\1********\2",
        sanitized,
    )

    # Redact generic secret assignments
    sanitized = re.sub(
        r"((?:api_key|apikey|secret_key|client_secret|auth_token)\s*[:=]\s*['\"])[A-Za-z0-9_\-]{20,}(['\"])",
        r"\1************************\2",
        sanitized,
        flags=re.IGNORECASE,
    )

    # Redact Slack webhooks
    sanitized = re.sub(
        r"(https://hooks\.slack\.com/services/)T[a-zA-Z0-9_]+/B[a-zA-Z0-9_]+/[a-zA-Z0-9_]+",
        r"\1****/****/****",
        sanitized,
    )

    # Redact Private key contents
    if "-----BEGIN" in sanitized and "PRIVATE KEY-----" in sanitized:
        sanitized = re.sub(
            r"-----BEGIN ((?:[A-Z]+ )*PRIVATE KEY)-----.*?-----END \1-----",
            "[REDACTED PRIVATE KEY]",
            sanitized,
            flags=re.DOTALL,
        )

    return sanitized


_SYNTHETIC_MARKERS = (
    "test",
    "dummy",
    "mock",
    "example",
    "placeholder",
    "fake",
    "fixture",
    "canary",
    "sample",
    "xxxx",
    "aaaa",
    "0000",
    "1234",
    "secret_body",
    "<user>",
    "<password>",
    "<host>",
    "://u:p@",
    ".internal:",
    "dpg-example",
)


def _is_test_or_doc_path(file_path: str) -> bool:
    p = Path(file_path)
    parts_lower = {part.lower() for part in p.parts}
    if parts_lower & {"tests", "test", "__tests__", "fixtures", "docs", "examples"}:
        return True
    name_lower = p.name.lower()
    if name_lower.startswith("test_") or any(
        name_lower.endswith(suffix) for suffix in ("_test.py", ".test.ts", ".test.tsx", ".spec.ts", ".spec.tsx")
    ):
        return True
    return p.suffix.lower() in {".md", ".rst"}


def _is_synthetic_secret_match(file_path: str, line: str, matched_text: str) -> bool:
    if not _is_test_or_doc_path(file_path):
        return False
    combined = f"{line} {matched_text}".lower()
    if any(marker in combined for marker in _SYNTHETIC_MARKERS):
        return True
    if "-----begin " in combined and "private key-----" in combined:
        # Assignment templates (header = "-----BEGIN...") or tiny fake inline test PEMs
        if "-----end " not in combined:
            return True
        inner = line.split("PRIVATE KEY-----", 1)[-1].split("-----END", 1)[0].replace(r"\n", "").strip()
        if len(inner) < 64:
            return True
    # Repeated single-character dummy tokens (e.g. 'ghp_aaaaaa...')
    token_body = matched_text.split("_", 1)[-1] if "_" in matched_text else matched_text
    return len(set(token_body)) <= 3


class SecretScanner:
    """Detects credentials, keys, and tokens with immediate sanitization."""

    def scan_file(self, file_path: str, content: str) -> list[FindingRecord]:
        findings: list[FindingRecord] = []
        lines = content.splitlines()
        in_test_or_doc = _is_test_or_doc_path(file_path)

        for idx, line in enumerate(lines, start=1):
            for name, pattern, cwe in SECRET_PATTERNS:
                match = pattern.search(line)
                if match:
                    is_key = name == "Private RSA/SSH Key"
                    if is_key and line[match.end():].startswith(r"\n[REDACTED SENSITIVE KEY CONTENT]\n-----END PRIVATE KEY-----"):
                        continue
                    sanitized_line = f"{name}: ****"
                    synthetic = _is_synthetic_secret_match(file_path, line, match.group(0))
                    if synthetic:
                        title = f"Synthetic test or fixture pattern: {name}"
                        description = (
                            "[SYNTHETIC_TEST_FIXTURE] A placeholder/fixture credential pattern matched in test or "
                            "documentation code. Still redacted cleanly; verify no real credential is committed."
                        )
                        severity = "info"
                        confidence = "low"
                    elif in_test_or_doc:
                        title = f"Possible {name} in test or fixture code"
                        description = (
                            "A credential pattern matched in test or fixture code. "
                            "Credential validity has not been established."
                        )
                        severity = "low"
                        confidence = "low"
                    else:
                        title = f"Possible {name}"
                        description = "A credential pattern matched. Credential validity has not been established."
                        severity = "critical"
                        confidence = "medium"

                    findings.append(
                        FindingRecord(
                            category="secret",
                            scanner="orion-secret-patterns",
                            rule_id=f"secret-{name.lower().replace(' ', '-')}",
                            title=title,
                            description=description,
                            severity=severity,
                            confidence=confidence,
                            file_path=file_path,
                            line_start=idx,
                            line_end=idx,
                            sanitized_evidence=sanitized_line,
                            remediation_guidance=(
                                "Check whether this value is synthetic or an issued credential. "
                                "If it is an issued credential, revoke it and remove it from source."
                            ),
                            cwe=cwe,
                        )
                    )
        return findings


# ---------------------------------------------------------------------------
# Static Application Security Testing (SAST) Scanner
# ---------------------------------------------------------------------------


class PythonASTSecurityVisitor(ast.NodeVisitor):
    """AST visitor detecting high-impact security anti-patterns in Python."""

    def __init__(self, file_path: str, lines: list[str]) -> None:
        self.file_path = file_path
        self.lines = lines
        self.findings: list[FindingRecord] = []

    def _get_line_evidence(self, lineno: int) -> str:
        if 1 <= lineno <= len(self.lines):
            return sanitize_secret_text(self.lines[lineno - 1].strip())
        return ""

    def visit_Call(self, node: ast.Call) -> None:
        func_name = ""
        if isinstance(node.func, ast.Name):
            func_name = node.func.id
        elif isinstance(node.func, ast.Attribute):
            func_name = node.func.attr

        if isinstance(node.func, ast.Attribute) and func_name == "execute" and node.args:
            query = node.args[0]
            literal = ""
            if isinstance(query, ast.JoinedStr) and any(isinstance(v, ast.FormattedValue) for v in query.values):
                literal = " ".join(v.value for v in query.values if isinstance(v, ast.Constant) and isinstance(v.value, str))
            elif (
                isinstance(query, ast.BinOp) and isinstance(query.op, ast.Mod)
                and isinstance(query.left, ast.Constant) and isinstance(query.left.value, str)
            ):
                literal = query.left.value
            if re.search(r"\b(?:SELECT|INSERT|UPDATE|DELETE|DROP)\b", literal, re.IGNORECASE):
                self.findings.append(FindingRecord(
                    category="sast", scanner="native-ast", rule_id="py-sql-injection-raw-query",
                    title="SQL query constructed with string interpolation",
                    description="Interpolating untrusted values into SQL can change the query.",
                    severity="high", confidence="medium", file_path=self.file_path,
                    line_start=node.lineno, line_end=node.end_lineno,
                    sanitized_evidence=self._get_line_evidence(node.lineno),
                    remediation_guidance="Pass values as bound query parameters.", cwe="CWE-89",
                ))

        # 1. Command Injection: eval() / exec()
        builtin_call = isinstance(node.func, ast.Name) or (
            isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "builtins"
        )
        if builtin_call and func_name in ("eval", "exec"):
            evidence = self._get_line_evidence(node.lineno)
            self.findings.append(
                FindingRecord(
                    category="sast",
                    scanner="native-ast",
                    rule_id="py-code-execution-eval-exec",
                    title="Arbitrary Code Execution via eval() or exec()",
                    description=(
                        f"Dynamic execution with '{func_name}' allows arbitrary code execution if untrusted "
                        "input reaches this function."
                    ),
                    severity="critical",
                    confidence="high",
                    file_path=self.file_path,
                    line_start=node.lineno,
                    line_end=node.lineno,
                    sanitized_evidence=evidence,
                    remediation_guidance="Replace dynamic evaluation with static data parsing (e.g. json.loads or ast.literal_eval).",
                    cwe="CWE-95",
                    ai_explanation=(
                        f"Invoking `{func_name}()` dynamically evaluates expressions as Python code. "
                        "If attacker-controlled input reaches this call, it permits full remote code execution."
                    ),
                )
            )

        # 2. Insecure Deserialization: pickle.loads / yaml.load
        elif func_name in ("loads", "load"):
            module = getattr(node.func, "value", None)
            mod_name = getattr(module, "id", "")
            if mod_name == "pickle":
                evidence = self._get_line_evidence(node.lineno)
                self.findings.append(
                    FindingRecord(
                        category="sast",
                        scanner="native-ast",
                        rule_id="py-insecure-deserialization-pickle",
                        title="Insecure Deserialization via pickle",
                        description="Unpickling untrusted data can lead to arbitrary remote code execution via __reduce__ payloads.",
                        severity="critical",
                        confidence="high",
                        file_path=self.file_path,
                        line_start=node.lineno,
                        line_end=node.lineno,
                        sanitized_evidence=evidence,
                        remediation_guidance="Use secure serialization formats like JSON, Protocol Buffers, or HMAC-signed envelopes.",
                        cwe="CWE-502",
                    )
                )
            elif mod_name == "yaml":
                # Check if Loader is SafeLoader
                has_safe_loader = any(
                    isinstance(kw, ast.keyword) and "safe" in getattr(kw.value, "id", "").lower()
                    for kw in node.keywords
                )
                if not has_safe_loader:
                    evidence = self._get_line_evidence(node.lineno)
                    self.findings.append(
                        FindingRecord(
                            category="sast",
                            scanner="native-ast",
                            rule_id="py-insecure-yaml-load",
                            title="Unsafe YAML Deserialization",
                            description="yaml.load without yaml.SafeLoader can instantiate arbitrary Python objects.",
                            severity="high",
                            confidence="high",
                            file_path=self.file_path,
                            line_start=node.lineno,
                            line_end=node.lineno,
                            sanitized_evidence=evidence,
                            remediation_guidance="Use yaml.safe_load(data) instead of yaml.load(data).",
                            cwe="CWE-502",
                            ai_proposed_patch=(
                                f"--- a/{self.file_path}\n"
                                f"+++ b/{self.file_path}\n"
                                f"@@ -{node.lineno},1 +{node.lineno},1 @@\n"
                                f"-{evidence}\n"
                                f"+data = yaml.safe_load(stream)\n"
                            ),
                        )
                    )

        # 3. Unsafe Subprocess Execution with shell=True
        elif func_name in ("Popen", "run", "call", "check_call", "check_output", "system"):
            is_os_system = func_name == "system"
            has_shell_true = any(
                isinstance(kw, ast.keyword)
                and kw.arg == "shell"
                and getattr(kw.value, "value", False) is True
                for kw in node.keywords
            )
            if is_os_system or has_shell_true:
                evidence = self._get_line_evidence(node.lineno)
                self.findings.append(
                    FindingRecord(
                        category="sast",
                        scanner="native-ast",
                        rule_id="py-subprocess-shell-true",
                        title="Command Injection Risk via Subprocess Shell Execution",
                        description="Executing commands with shell=True or os.system() enables command chaining and shell injection.",
                        severity="high",
                        confidence="high",
                        file_path=self.file_path,
                        line_start=node.lineno,
                        line_end=node.lineno,
                        sanitized_evidence=evidence,
                        remediation_guidance="Pass command arguments as a list with shell=False (e.g. subprocess.run(['cmd', arg], shell=False)).",
                        cwe="CWE-78",
                        ai_explanation=(
                            "Invoking the system shell allows metacharacters such as ';', '&&', or '|' "
                            "to be interpreted. Passing an argument list without shell=True avoids invoking the shell interpreter entirely."
                        ),
                    )
                )

        # 4. Insecure Hash: md5, sha1
        elif func_name in ("md5", "sha1"):
            mod = getattr(node.func, "value", None)
            if getattr(mod, "id", "") == "hashlib":
                non_security = any(
                    kw.arg == "usedforsecurity" and isinstance(kw.value, ast.Constant) and kw.value.value is False
                    for kw in node.keywords
                )
                evidence = self._get_line_evidence(node.lineno)
                git_object_digest = func_name == "sha1" and any(
                    marker in evidence for marker in ('"blob ', "'blob ", '"tree ', "'tree ", '"commit ', "'commit ")
                )
                if not non_security and not git_object_digest:
                    self.findings.append(
                        FindingRecord(
                            category="sast",
                            scanner="native-ast",
                            rule_id="py-weak-cryptographic-hash",
                            title=f"Weak Cryptographic Hash Function: {func_name}",
                            description=f"{func_name.upper()} is cryptographically broken and vulnerable to collision attacks.",
                            severity="medium",
                            confidence="high",
                            file_path=self.file_path,
                            line_start=node.lineno,
                            line_end=node.lineno,
                            sanitized_evidence=evidence,
                            remediation_guidance="Upgrade to SHA-256 or SHA-512 via hashlib.sha256().",
                            cwe="CWE-328",
                        )
                    )

        self.generic_visit(node)


class SASTScanner:
    """Multi-language static application security testing scanner."""

    def scan_python(self, file_path: str, content: str) -> list[FindingRecord]:
        findings: list[FindingRecord] = []
        lines = content.splitlines()

        # AST-based inspection
        try:
            tree = ast.parse(content, filename=file_path)
            visitor = PythonASTSecurityVisitor(file_path, lines)
            visitor.visit(tree)
            findings.extend(visitor.findings)
        except SyntaxError:
            pass

        for idx, line in enumerate(lines, start=1):
            # SSRF via unvalidated requests
            if re.search(r"\b(?:requests|httpx)\.(?:get|post|put|delete)\(\s*(?:url|target_url|input_url|request\.)", line) and "timeout" not in line:
                evidence = sanitize_secret_text(line.strip())
                findings.append(
                    FindingRecord(
                        category="sast",
                        scanner="native-heuristic",
                        rule_id="py-ssrf-missing-timeout",
                        title="Potential Server-Side Request Forgery (SSRF) or Unbounded Request",
                        description="HTTP request made to dynamic URL without explicit timeout or URL validation.",
                        severity="medium",
                        confidence="medium",
                        file_path=file_path,
                        line_start=idx,
                        line_end=idx,
                        sanitized_evidence=evidence,
                        remediation_guidance="Validate destination URLs against an allowlist and always configure an explicit timeout.",
                        cwe="CWE-918",
                    )
                )

        return findings

    def scan_javascript(self, file_path: str, content: str) -> list[FindingRecord]:
        findings: list[FindingRecord] = []
        lines = content.splitlines()

        for idx, line in enumerate(lines, start=1):
            # dangerouslySetInnerHTML
            if "dangerouslySetInnerHTML" in line:
                evidence = sanitize_secret_text(line.strip())
                findings.append(
                    FindingRecord(
                        category="sast",
                        scanner="native-heuristic",
                        rule_id="js-react-dangerously-set-inner-html",
                        title="Cross-Site Scripting (XSS) via dangerouslySetInnerHTML",
                        description="Rendering unsanitized HTML directly into the DOM can lead to DOM-based XSS attacks.",
                        severity="high",
                        confidence="high",
                        file_path=file_path,
                        line_start=idx,
                        line_end=idx,
                        sanitized_evidence=evidence,
                        remediation_guidance="Sanitize HTML using DOMPurify before rendering, or prefer standard JSX children.",
                        cwe="CWE-79",
                    )
                )

            # child_process.exec with template literals
            if re.search(r"child_process\.(?:exec|execSync)\(\s*`.*`", line):
                evidence = sanitize_secret_text(line.strip())
                findings.append(
                    FindingRecord(
                        category="sast",
                        scanner="native-heuristic",
                        rule_id="js-command-injection-exec",
                        title="Command Injection via child_process.exec()",
                        description="Executing shell commands constructed from template literals enables command injection.",
                        severity="critical",
                        confidence="high",
                        file_path=file_path,
                        line_start=idx,
                        line_end=idx,
                        sanitized_evidence=evidence,
                        remediation_guidance="Use child_process.execFile() or spawn() with separated argument arrays.",
                        cwe="CWE-78",
                    )
                )

        return findings


# ---------------------------------------------------------------------------
# Software Composition Analysis (SCA) Scanner
# ---------------------------------------------------------------------------

# Built-in offline advisory database of real CVEs for common packages
KNOWN_VULNERABILITIES: list[dict[str, Any]] = [
    {
        "ecosystem": "PyPI",
        "package": "requests",
        "vulnerable_below": "2.31.0",
        "cve": "CVE-2023-32681",
        "severity": "medium",
        "title": "Requests Proxy-Authorization Header Leak",
        "description": "Requests leaks Proxy-Authorization headers to destination servers when following HTTPS redirects.",
        "remediation": "Upgrade requests to version 2.31.0 or newer.",
    },
    {
        "ecosystem": "PyPI",
        "package": "urllib3",
        "vulnerable_below": "2.0.7",
        "cve": "CVE-2023-45803",
        "severity": "high",
        "title": "urllib3 Cookie Request Header Leak",
        "description": "urllib3 does not remove Cookie headers upon redirect to different origins.",
        "remediation": "Upgrade urllib3 to version 2.0.7 or newer.",
    },
    {
        "ecosystem": "PyPI",
        "package": "flask",
        "vulnerable_below": "2.2.5",
        "cve": "CVE-2023-30861",
        "severity": "high",
        "title": "Flask Session Cookie Secret Leak",
        "description": "High-severity cookie parsing flaw leading to session disclosure when caching proxies are used.",
        "remediation": "Upgrade flask to version 2.2.5 or newer.",
    },
    {
        "ecosystem": "PyPI",
        "package": "cryptography",
        "vulnerable_below": "41.0.6",
        "cve": "CVE-2023-49083",
        "severity": "medium",
        "title": "NULL-pointer dereference in PKCS7 parsing",
        "description": "Calling load_pem_pkcs7_certificates with malformed input causes denial of service.",
        "remediation": "Upgrade cryptography to version 41.0.6 or newer.",
    },
    {
        "ecosystem": "npm",
        "package": "axios",
        "vulnerable_below": "1.6.0",
        "cve": "CVE-2023-45857",
        "severity": "high",
        "title": "Axios Cross-Site Request Forgery (CSRF) via XSRF-TOKEN",
        "description": "Axios leaks confidential cookies across origins on absolute URL redirects.",
        "remediation": "Upgrade axios to version 1.6.0 or newer.",
    },
    {
        "ecosystem": "npm",
        "package": "express",
        "vulnerable_below": "4.19.2",
        "cve": "CVE-2024-29041",
        "severity": "medium",
        "title": "Express Open Redirect Vulnerability",
        "description": "Malformed redirect URLs can lead to unexpected client open redirection.",
        "remediation": "Upgrade express to version 4.19.2 or newer.",
    },
    {
        "ecosystem": "npm",
        "package": "jsonwebtoken",
        "vulnerable_below": "9.0.0",
        "cve": "CVE-2022-23529",
        "severity": "critical",
        "title": "jsonwebtoken Arbitrary File Write / Code Execution",
        "description": "Untrusted secret keys can trigger code execution via toString overrides in verify().",
        "remediation": "Upgrade jsonwebtoken to version 9.0.0 or newer.",
    },
]


def _version_is_older(version_str: str, target_str: str) -> bool:
    """Performs lightweight semver comparison without requiring external packaging library."""
    try:
        def clean(v: str) -> list[int]:
            nums = re.findall(r"\d+", v)
            return [int(n) for n in nums[:3]]

        v1 = clean(version_str)
        v2 = clean(target_str)
        while len(v1) < 3:
            v1.append(0)
        while len(v2) < 3:
            v2.append(0)
        return v1 < v2
    except Exception:
        return False


class SCAScanner:
    """Inspects manifest files and matches dependencies against CVE registries."""

    def scan_manifest(self, file_path: str, content: str) -> list[FindingRecord]:
        findings: list[FindingRecord] = []
        basename = os.path.basename(file_path).lower()

        # 1. Python requirements.txt
        if basename in ("requirements.txt", "requirements-dev.txt", "requirements.in"):
            findings.extend(self._scan_requirements_txt(file_path, content))

        # 2. Node package.json
        elif basename == "package.json":
            findings.extend(self._scan_package_json(file_path, content))

        return findings

    def _scan_requirements_txt(self, file_path: str, content: str) -> list[FindingRecord]:
        findings: list[FindingRecord] = []
        lines = content.splitlines()

        for idx, line in enumerate(lines, start=1):
            line_clean = line.strip()
            if not line_clean or line_clean.startswith("#"):
                continue

            match = re.match(r"^([a-zA-Z0-9_\-]+)\s*(?:==|<=|>=|<|>|~=)\s*([0-9a-zA-Z\.\-]+)", line_clean)
            if not match:
                continue

            pkg_name = match.group(1).lower()
            version = match.group(2)

            for adv in KNOWN_VULNERABILITIES:
                if adv["ecosystem"] == "PyPI" and adv["package"] == pkg_name and _version_is_older(version, adv["vulnerable_below"]):
                    findings.append(
                            FindingRecord(
                                category="sca",
                                scanner="orion-dependency-heuristic",
                                rule_id=f"sca-{adv['cve'].lower()}",
                                title=f"Vulnerable Dependency: {pkg_name} {version} ({adv['cve']})",
                                description=adv["description"],
                                severity=adv["severity"],
                                confidence="high",
                                file_path=file_path,
                                line_start=idx,
                                line_end=idx,
                                sanitized_evidence=line_clean,
                                remediation_guidance=adv["remediation"],
                                cve=adv["cve"],
                                cwe="CWE-1395",
                                ai_explanation=(
                                    f"The dependency '{pkg_name}' version {version} is vulnerable to {adv['cve']}. "
                                    f"Fixed in version {adv['vulnerable_below']}+."
                                ),
                                ai_proposed_patch=(
                                    f"--- a/{file_path}\n"
                                    f"+++ b/{file_path}\n"
                                    f"@@ -{idx},1 +{idx},1 @@\n"
                                    f"-{line_clean}\n"
                                    f"+{pkg_name}>={adv['vulnerable_below']}\n"
                                ),
                            )
                        )
        return findings

    def _scan_package_json(self, file_path: str, content: str) -> list[FindingRecord]:
        findings: list[FindingRecord] = []
        try:
            data = json.loads(content)
        except Exception:
            return findings

        deps = {**data.get("dependencies", {}), **data.get("devDependencies", {})}

        for pkg_name, ver_spec in deps.items():
            clean_ver = re.sub(r"[^0-9\.]", "", str(ver_spec))
            if not clean_ver:
                continue

            for adv in KNOWN_VULNERABILITIES:
                if adv["ecosystem"] == "npm" and adv["package"] == pkg_name.lower() and _version_is_older(clean_ver, adv["vulnerable_below"]):
                    findings.append(
                            FindingRecord(
                                category="sca",
                                scanner="orion-dependency-heuristic",
                                rule_id=f"sca-{adv['cve'].lower()}",
                                title=f"Vulnerable Package: {pkg_name}@{ver_spec} ({adv['cve']})",
                                description=adv["description"],
                                severity=adv["severity"],
                                confidence="high",
                                file_path=file_path,
                                sanitized_evidence=f'"{pkg_name}": "{ver_spec}"',
                                remediation_guidance=adv["remediation"],
                                cve=adv["cve"],
                                cwe="CWE-1395",
                                ai_explanation=(
                                    f"Package '{pkg_name}' version {ver_spec} suffers from {adv['cve']}. "
                                    f"Update to {adv['vulnerable_below']} or higher."
                                ),
                            )
                        )
        return findings


# ---------------------------------------------------------------------------
# CI/CD & Workflow Security Scanner
# ---------------------------------------------------------------------------


class WorkflowSecurityScanner:
    """Audits GitHub Actions workflow files for supply chain & execution risks."""

    def scan_workflow(self, file_path: str, content: str) -> list[FindingRecord]:
        findings: list[FindingRecord] = []
        lines = content.splitlines()

        # 1. pwn request detection: pull_request_target with untrusted head checkout
        has_pr_target = "pull_request_target" in content
        has_head_checkout = re.search(r"ref:\s*\${{\s*github\.event\.pull_request\.head\.sha\s*}}", content)
        if has_pr_target and has_head_checkout:
            findings.append(
                FindingRecord(
                    category="workflow",
                    scanner="orion-workflow-analyzer",
                    rule_id="gha-pwn-request-pr-target",
                    title="Critical GitHub Actions Vulnerability: Pwn Request via pull_request_target",
                    description=(
                        "Workflow triggers on 'pull_request_target' with elevated repository permissions, "
                        "while checking out untrusted code from the pull request head SHA. "
                        "This permits external pull requests to steal repository secrets or compromise CI runners."
                    ),
                    severity="critical",
                    confidence="high",
                    file_path=file_path,
                    sanitized_evidence="pull_request_target: + ref: ${{ github.event.pull_request.head.sha }}",
                    remediation_guidance=(
                        "1. Change trigger to 'pull_request' which runs with restricted permissions.\n"
                        "2. Never check out untrusted pull request code in a pull_request_target workflow."
                    ),
                    cwe="CWE-829",
                    ai_explanation=(
                        "Workflows using `pull_request_target` run with the write permissions and secrets of the base repository. "
                        "Checking out the untrusted head commit enables arbitrary script injection."
                    ),
                )
            )

        # 2. Unpinned 3rd-party Actions
        for idx, line in enumerate(lines, start=1):
            match = re.match(
                r"""^\s*(?:-\s*)?uses:\s*['"]?([\w.-]+/[\w.-]+(?:/[\w./-]+)?)@([^'"\s#]+)""",
                line,
            )
            if match:
                action_name = match.group(1)
                ref = match.group(2)
                # If ref is not a 40-char commit SHA
                if not re.fullmatch(r"[0-9a-fA-F]{40}", ref):
                    evidence = sanitize_secret_text(line.strip())
                    findings.append(
                        FindingRecord(
                            category="workflow",
                            scanner="orion-workflow-analyzer",
                            rule_id="gha-unpinned-action",
                            title=f"Unpinned GitHub Action: {action_name}@{ref}",
                            description=(
                                f"Action '{action_name}' is pinned to a mutable tag or branch ('{ref}') "
                                "instead of an immutable full commit SHA. Mutable tags introduce supply-chain risks."
                            ),
                            severity="low",
                            confidence="medium",
                            file_path=file_path,
                            line_start=idx,
                            line_end=idx,
                            sanitized_evidence=evidence,
                            remediation_guidance=f"Pin '{action_name}' to a full 40-character commit SHA (e.g. {action_name}@<sha>).",
                            cwe="CWE-1357",
                        )
                    )

        return findings


# ---------------------------------------------------------------------------
# Master Security Scanning Engine
# ---------------------------------------------------------------------------


class SecurityScanningEngine:
    """Coordinates SAST, SCA, Secret, and Workflow scanning over a repository sandbox."""

    def __init__(self) -> None:
        self.secret_scanner = SecretScanner()
        self.sast_scanner = SASTScanner()
        self.sca_scanner = SCAScanner()
        self.workflow_scanner = WorkflowSecurityScanner()

    def _run_external_tools(
        self,
        repo_root: Path,
        enabled: set[str],
        coverage: dict[str, Any],
        external_tools: set[str] | None = None,
    ) -> list[FindingRecord]:
        """Runs installed external security CLIs (gitleaks, semgrep, pip-audit, npm audit) safely and reports real tool status."""
        selected = {t.lower() for t in external_tools} if external_tools is not None else None
        tool_statuses: dict[str, Any] = {
            "orion-secret-patterns": {"status": "completed" if "secrets" in enabled else "skipped", "kind": "heuristic"},
            "native-ast": {"status": "completed" if "sast" in enabled else "skipped", "kind": "ast"},
            "native-heuristic": {"status": "completed" if "sast" in enabled else "skipped", "kind": "heuristic"},
            "orion-dependency-heuristic": {"status": "completed" if "sca" in enabled else "skipped", "kind": "heuristic"},
            "orion-workflow-analyzer": {"status": "completed" if "workflows" in enabled else "skipped", "kind": "heuristic"},
        }
        findings: list[FindingRecord] = []
        root_resolved = repo_root.resolve()

        def _rel(raw_path: str) -> str:
            try:
                candidate = Path(raw_path)
                if candidate.is_absolute():
                    return candidate.resolve().relative_to(root_resolved).as_posix()
                return candidate.as_posix()
            except Exception:
                return raw_path.replace("\\", "/")

        # 1. Gitleaks (secrets)
        if "secrets" in enabled:
            gitleaks_bin = shutil.which("gitleaks")
            if selected is not None and "gitleaks" not in selected:
                tool_statuses["gitleaks"] = {"status": "skipped", "reason": "interactive_chat_fast_mode"}
            elif not gitleaks_bin:
                tool_statuses["gitleaks"] = {"status": "unavailable", "reason": "binary_not_installed"}
            else:
                try:
                    proc = subprocess.run(
                        [
                            gitleaks_bin,
                            "detect",
                            "--no-git",
                            "--source",
                            str(repo_root),
                            "--report-format",
                            "json",
                            "--report-path",
                            "-",
                            "--no-banner",
                            "--exit-code",
                            "0",
                        ],
                        capture_output=True,
                        text=True,
                        timeout=20,
                        **_WIN_SUBPROCESS_KWARGS,
                    )
                    if proc.returncode == 0:
                        items = json.loads(proc.stdout or "[]")
                        if isinstance(items, list):
                            for item in items:
                                if not isinstance(item, dict):
                                    continue
                                rel_f = _rel(str(item.get("File", "repository")))
                                is_syn = _is_synthetic_secret_match(
                                    rel_f, str(item.get("RuleID", "")), str(item.get("Match", ""))
                                )
                                findings.append(
                                    FindingRecord(
                                        category="secret",
                                        scanner="gitleaks",
                                        rule_id=str(item.get("RuleID") or "gitleaks-secret"),
                                        title=f"Gitleaks: {item.get('Description') or item.get('RuleID') or 'Secret'}",
                                        description=(
                                            "[SYNTHETIC_TEST_FIXTURE] Pattern matched in test/doc context."
                                            if is_syn
                                            else "External gitleaks secret pattern matched. Value redacted."
                                        ),
                                        severity="info" if is_syn else ("low" if _is_test_or_doc_path(rel_f) else "high"),
                                        confidence="low" if is_syn else "high",
                                        file_path=rel_f,
                                        line_start=int(item.get("StartLine") or 1),
                                        line_end=int(item.get("EndLine") or item.get("StartLine") or 1),
                                        sanitized_evidence="Gitleaks match: ****",
                                        remediation_guidance="Revoke compromised credentials and remove from source.",
                                        cwe="CWE-798",
                                    )
                                )
                        tool_statuses["gitleaks"] = {"status": "completed", "kind": "external"}
                    else:
                        tool_statuses["gitleaks"] = {"status": "error", "exit_code": proc.returncode}
                except Exception as exc:
                    tool_statuses["gitleaks"] = {"status": "error", "reason": type(exc).__name__}

        # 2. Semgrep (SAST)
        if "sast" in enabled:
            semgrep_bin = shutil.which("semgrep")
            if selected is not None and "semgrep" not in selected:
                tool_statuses["semgrep"] = {"status": "skipped", "reason": "interactive_chat_fast_mode"}
            elif not semgrep_bin:
                tool_statuses["semgrep"] = {"status": "unavailable", "reason": "binary_not_installed"}
            else:
                try:
                    proc = subprocess.run(
                        [semgrep_bin, "scan", "--json", "--quiet", str(repo_root)],
                        capture_output=True,
                        text=True,
                        timeout=30,
                        **_WIN_SUBPROCESS_KWARGS,
                    )
                    if proc.returncode in (0, 1) and proc.stdout.strip():
                        parsed = json.loads(proc.stdout)
                        for res in parsed.get("results", []):
                            extra = res.get("extra", {})
                            rel_f = _rel(str(res.get("path", "repository")))
                            sev_raw = str(extra.get("severity", "WARNING")).lower()
                            sev = "high" if sev_raw == "error" else ("medium" if sev_raw == "warning" else "low")
                            findings.append(
                                FindingRecord(
                                    category="sast",
                                    scanner="semgrep",
                                    rule_id=str(res.get("check_id") or "semgrep-rule"),
                                    title=f"Semgrep: {res.get('check_id', 'Finding')}",
                                    description=str(extra.get("message") or "Static analysis finding from Semgrep."),
                                    severity=sev,
                                    confidence="high",
                                    file_path=rel_f,
                                    line_start=int(res.get("start", {}).get("line") or 1),
                                    line_end=int(res.get("end", {}).get("line") or 1),
                                    sanitized_evidence=sanitize_secret_text(str(extra.get("lines") or "")[:300]),
                                    remediation_guidance="Inspect and remediate according to the Semgrep rule.",
                                )
                            )
                        tool_statuses["semgrep"] = {"status": "completed", "kind": "external"}
                    else:
                        tool_statuses["semgrep"] = {"status": "error", "exit_code": proc.returncode}
                except Exception as exc:
                    tool_statuses["semgrep"] = {"status": "error", "reason": type(exc).__name__}

        # 3. External SCA tools (pip-audit / npm audit on lockfiles only)
        if "sca" in enabled:
            if selected is not None and "pip-audit" not in selected:
                tool_statuses["pip-audit"] = {"status": "skipped", "reason": "interactive_chat_fast_mode"}
            else:
                pip_audit_bin = shutil.which("pip-audit")
                req_files = [
                    Path(f) for f in coverage.get("files_scanned", [])
                    if Path(f).name.lower() in {"requirements.txt", "requirements-dev.txt"}
                ]
                if not req_files:
                    tool_statuses["pip-audit"] = {"status": "skipped", "reason": "no_requirements_manifest"}
                elif not pip_audit_bin:
                    tool_statuses["pip-audit"] = {"status": "unavailable", "reason": "binary_not_installed"}
                else:
                    try:
                        for rel_req in req_files[:3]:
                            proc = subprocess.run(
                                [pip_audit_bin, "-r", str(repo_root / rel_req), "-f", "json", "--progress-spinner", "off"],
                                capture_output=True,
                                text=True,
                                timeout=30,
                                **_WIN_SUBPROCESS_KWARGS,
                            )
                            if proc.stdout.strip().startswith(("{", "[")):
                                audit_data = json.loads(proc.stdout)
                                deps = audit_data.get("dependencies", []) if isinstance(audit_data, dict) else audit_data
                                for dep in deps:
                                    for vuln in dep.get("vulns", []):
                                        vid = str(vuln.get("id") or "PYSEC")
                                        findings.append(
                                            FindingRecord(
                                                category="sca",
                                                scanner="pip-audit",
                                                rule_id=f"pip-audit-{vid.lower()}",
                                                title=f"pip-audit: {dep.get('name')}=={dep.get('version')} ({vid})",
                                                description=str(vuln.get("description") or "PyPI advisory reported by pip-audit."),
                                                severity="high",
                                                confidence="high",
                                                file_path=rel_req.as_posix(),
                                                cve=vid,
                                                cwe="CWE-1395",
                                                sanitized_evidence=f"{dep.get('name')}=={dep.get('version')}",
                                                remediation_guidance=f"Upgrade to fix versions: {', '.join(vuln.get('fix_versions', [])) or 'latest patched release'}.",
                                            )
                                        )
                        tool_statuses["pip-audit"] = {"status": "completed", "kind": "external"}
                    except Exception as exc:
                        tool_statuses["pip-audit"] = {"status": "error", "reason": type(exc).__name__}

            if selected is not None and "npm-audit" not in selected:
                tool_statuses["npm-audit"] = {"status": "skipped", "reason": "interactive_chat_fast_mode"}
            else:
                npm_bin = shutil.which("npm")
                lock_dirs = [
                    (repo_root / f).parent
                    for f in coverage.get("files_scanned", [])
                    if Path(f).name.lower() == "package-lock.json"
                ]
                if not lock_dirs:
                    tool_statuses["npm-audit"] = {"status": "skipped", "reason": "no_package_lockfile"}
                elif not npm_bin:
                    tool_statuses["npm-audit"] = {"status": "unavailable", "reason": "binary_not_installed"}
                else:
                    npm_timeout = 12 if selected is not None else 30
                    try:
                        npm_env = {
                            **os.environ,
                            "NODE_DISABLE_COMPILE_CACHE": "1",
                            "NPM_CONFIG_UPDATE_NOTIFIER": "false",
                        }
                        for lock_dir in lock_dirs[:3]:
                            proc = subprocess.run(
                                [npm_bin, "audit", "--json", "--package-lock-only"],
                                cwd=str(lock_dir),
                                env=npm_env,
                                capture_output=True,
                                text=True,
                                timeout=npm_timeout,
                                **_WIN_SUBPROCESS_KWARGS,
                            )
                            if proc.stdout.strip().startswith("{"):
                                audit_json = json.loads(proc.stdout)
                                vulns = audit_json.get("vulnerabilities", {})
                                rel_lock = _rel(str(lock_dir / "package-lock.json"))
                                if isinstance(vulns, dict):
                                    for pkg_name, vdata in vulns.items():
                                        if not isinstance(vdata, dict):
                                            continue
                                        sev = str(vdata.get("severity") or "medium").lower()
                                        if sev not in {"critical", "high", "medium", "low", "info"}:
                                            sev = "medium"
                                        findings.append(
                                            FindingRecord(
                                                category="sca",
                                                scanner="npm-audit",
                                                rule_id=f"npm-audit-{pkg_name}",
                                                title=f"npm audit: {pkg_name} ({sev})",
                                                description="npm audit advisory reported on package-lock.json.",
                                                severity=sev,
                                                confidence="high",
                                                file_path=rel_lock,
                                                cwe="CWE-1395",
                                                sanitized_evidence=f'"{pkg_name}": "{vdata.get("range", "*")}"',
                                                remediation_guidance="Run npm audit fix or upgrade affected dependency.",
                                            )
                                        )
                        tool_statuses["npm-audit"] = {"status": "completed", "kind": "external"}
                    except Exception as exc:
                        tool_statuses["npm-audit"] = {"status": "error", "reason": type(exc).__name__}

        coverage["tools"] = tool_statuses
        unavailable = [name for name, st in tool_statuses.items() if st.get("status") == "unavailable"]
        if unavailable:
            coverage["limitations"].append(
                f"External security CLIs unavailable on this host ({', '.join(sorted(unavailable))}); "
                "results for those checks rely on ORION built-in pattern/AST rules."
            )
        return findings

    def scan_directory(
        self,
        repo_root: Path,
        repo_id: str,
        changed_files_only: list[str] | None = None,
        max_file_size_bytes: int = 512 * 1024,
        active_scanners: list[str] | None = None,
        coverage: dict[str, Any] | None = None,
        expected_blobs: dict[str, str] | None = None,
        run_external_tools: bool = True,
        external_tools: set[str] | None = None,
    ) -> list[FindingRecord]:
        """Scans all eligible files in repo_root and returns deduplicated FindingRecords."""
        all_findings: list[FindingRecord] = []
        enabled = set(active_scanners if active_scanners is not None else ["sast", "sca", "secrets", "workflows"])
        cov = coverage if coverage is not None else {}
        cov.update(
            {
                "files_scanned": [],
                "files_skipped": [],
                "scanners": sorted(enabled),
                "tools": {},
                "limitations": [
                    "ORION built-in rules are heuristic/AST leads, not proof of runtime exploitability.",
                    "Built-in dependency checks use a bounded offline advisory catalog unless pip-audit/npm-audit execute.",
                ],
            }
        )
        ignore_dirs = {".git", "__pycache__", "node_modules", ".venv", ".pytest_cache", ".next", "dist", "build"}

        # Collect target file paths
        target_files: list[Path] = []
        if changed_files_only:
            for rel in changed_files_only:
                p = (repo_root / rel).resolve()
                if p.is_file() and p.exists():
                    target_files.append(p)
        else:
            for root, dirs, files in os.walk(repo_root):
                # Prune ignored directories
                dirs[:] = [d for d in dirs if d not in ignore_dirs]
                for f in files:
                    target_files.append(Path(root) / f)

        for p in target_files:
            try:
                rel_path = p.relative_to(repo_root).as_posix()
            except ValueError:
                continue

            # Skip large or binary files
            try:
                if p.is_symlink() or not p.resolve().is_relative_to(repo_root.resolve()):
                    continue
                stat = p.stat()
                if stat.st_size > max_file_size_bytes or stat.st_size == 0:
                    cov["files_skipped"].append(rel_path)
                    continue
                data = p.read_bytes()
                if expected_blobs is not None:
                    digest = hashlib.sha1(f"blob {len(data)}\0".encode() + data, usedforsecurity=False).hexdigest()
                    if expected_blobs.get(rel_path) != digest:
                        cov["files_skipped"].append(rel_path)
                        continue
                content = data.decode("utf-8")
            except Exception:
                cov["files_skipped"].append(rel_path)
                continue
            cov["files_scanned"].append(rel_path)

            ext = p.suffix.lower()
            name = p.name.lower()

            # 1. Secret scanning on all text files
            if "secrets" in enabled:
                all_findings.extend(self.secret_scanner.scan_file(rel_path, content))

            # 2. SAST scanning
            if "sast" in enabled and ext == ".py":
                all_findings.extend(self.sast_scanner.scan_python(rel_path, content))
            elif "sast" in enabled and ext in (".js", ".jsx", ".ts", ".tsx"):
                all_findings.extend(self.sast_scanner.scan_javascript(rel_path, content))

            # 3. SCA scanning on manifests
            if "sca" in enabled and name in ("requirements.txt", "requirements-dev.txt", "requirements.in", "package.json"):
                all_findings.extend(self.sca_scanner.scan_manifest(rel_path, content))

            # 4. CI/CD workflow security
            if "workflows" in enabled and ".github/workflows" in rel_path and ext in (".yml", ".yaml"):
                all_findings.extend(self.workflow_scanner.scan_workflow(rel_path, content))

        if run_external_tools and changed_files_only is None:
            all_findings.extend(
                self._run_external_tools(repo_root, enabled, cov, external_tools=external_tools)
            )
        elif not run_external_tools:
            cov["tools"] = {
                "orion-secret-patterns": {"status": "completed" if "secrets" in enabled else "skipped", "kind": "heuristic"},
                "native-ast": {"status": "completed" if "sast" in enabled else "skipped", "kind": "ast"},
                "native-heuristic": {"status": "completed" if "sast" in enabled else "skipped", "kind": "heuristic"},
                "orion-dependency-heuristic": {"status": "completed" if "sca" in enabled else "skipped", "kind": "heuristic"},
                "orion-workflow-analyzer": {"status": "completed" if "workflows" in enabled else "skipped", "kind": "heuristic"},
                "gitleaks": {"status": "skipped", "reason": "interactive_chat_fast_mode"},
                "semgrep": {"status": "skipped", "reason": "interactive_chat_fast_mode"},
                "pip-audit": {"status": "skipped", "reason": "interactive_chat_fast_mode"},
                "npm-audit": {"status": "skipped", "reason": "interactive_chat_fast_mode"},
            }

        return all_findings

    async def ingest_github_alerts(
        self,
        repo_full_name: str,
        token: str,
        base_url: str = "https://api.github.com",
        statuses: dict[str, Any] | None = None,
    ) -> list[FindingRecord]:
        """Ingests official Code Scanning, Dependabot, and Secret Scanning alerts from GitHub."""
        findings: list[FindingRecord] = []
        statuses = statuses if statuses is not None else {}
        headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "User-Agent": "ORION-Autonomous-Platform",
            "X-GitHub-Api-Version": "2022-11-28",
        }

        async with httpx.AsyncClient(timeout=15.0) as client:
            async def fetch_alerts(endpoint: str, scanner: str) -> list[dict[str, Any]] | None:
                collected: list[dict[str, Any]] = []
                try:
                    for page in range(1, 101):
                        response = await client.get(f"{base_url}/repos/{repo_full_name}/{endpoint}", headers=headers, params={"state": "open", "per_page": 100, "page": page})
                        if response.status_code != 200:
                            statuses[scanner] = {"status": "unavailable", "http_status": response.status_code}
                            return None
                        data = response.json()
                        if not isinstance(data, list):
                            raise ValueError("Expected alert list")
                        collected.extend(data)
                        if "next" not in response.links:
                            statuses[scanner] = {"status": "completed", "count": len(collected)}
                            return collected
                    statuses[scanner] = {"status": "partial", "code": "ALERT_PAGE_LIMIT"}
                    return collected
                except (httpx.HTTPError, ValueError):
                    statuses[scanner] = {"status": "unavailable", "code": "ALERT_FETCH_FAILED"}
                    return None
            # 1. Dependabot alerts
            try:
                alerts = await fetch_alerts("dependabot/alerts", "github_dependabot")
                if alerts is not None:
                    for alert in alerts:
                        sec_advisory = alert.get("security_advisory", {})
                        dep = alert.get("dependency", {})
                        pkg = dep.get("package", {}).get("name", "dependency")
                        findings.append(
                            FindingRecord(
                                category="sca",
                                scanner="github_dependabot",
                                rule_id=f"dependabot-{alert.get('number')}",
                                title=f"Dependabot Alert: {sec_advisory.get('summary', pkg)}",
                                description=sec_advisory.get("description", "Vulnerable dependency detected by GitHub Dependabot."),
                                severity=sec_advisory.get("severity", "medium").lower(),
                                confidence="high",
                                file_path=dep.get("manifest_path", "package.json"),
                                cve=sec_advisory.get("cve_id"),
                                cwe=sec_advisory.get("cwes", [{}])[0].get("cwe_id") if sec_advisory.get("cwes") else None,
                                remediation_guidance="Update package to patched version recommended by Dependabot.",
                                github_alert_id=str(alert.get("number")),
                                github_alert_url=alert.get("html_url"),
                            )
                        )
            except Exception as exc:
                statuses["github_dependabot"] = {"status": "unavailable", "code": "ALERT_PARSE_FAILED"}
                logger.debug("Dependabot alert sync skipped for %s: %s", repo_full_name, exc)

            # 2. Secret scanning alerts
            try:
                alerts = await fetch_alerts("secret-scanning/alerts", "github_secret_scanning")
                if alerts is not None:
                    for alert in alerts:
                        findings.append(
                            FindingRecord(
                                category="secret",
                                scanner="github_secret_scanning",
                                rule_id=f"gh-secret-{alert.get('number')}",
                                title=f"GitHub Secret Scanning: {alert.get('secret_type_display_name', 'Secret')}",
                                description="GitHub Secret Scanning detected a committed secret token.",
                                severity="critical",
                                confidence="high",
                                file_path=alert.get("locations_url", "repository"),
                                sanitized_evidence="[SECRET SANITIZED BY GITHUB]",
                                remediation_guidance="Revoke the exposed secret immediately.",
                                cwe="CWE-798",
                                github_alert_id=str(alert.get("number")),
                                github_alert_url=alert.get("html_url"),
                            )
                        )
            except Exception as exc:
                statuses["github_secret_scanning"] = {"status": "unavailable", "code": "ALERT_PARSE_FAILED"}
                logger.debug("Secret scanning alert sync skipped for %s: %s", repo_full_name, exc)

            alerts = await fetch_alerts("code-scanning/alerts", "github_code_scanning")
            try:
                for alert in alerts or []:
                    rule = alert.get("rule", {})
                    instance = alert.get("most_recent_instance", {})
                    location = instance.get("location", {})
                    findings.append(FindingRecord(category="sast", scanner="github_code_scanning", rule_id=f"github-code-{alert.get('number')}", title=rule.get("description") or rule.get("id", "GitHub code scanning alert"), description=instance.get("message", {}).get("text", "GitHub code scanning finding"), severity=rule.get("security_severity_level") or "medium", confidence="medium", file_path=location.get("path", "repository"), line_start=location.get("start_line", 0), line_end=location.get("end_line", 0), sanitized_evidence="See the authorized GitHub code scanning alert for details.", remediation_guidance="Review the rule and validate the finding against the pinned source.", github_alert_id=str(alert.get("number")), github_alert_url=alert.get("html_url")))
            except (KeyError, TypeError, ValueError):
                statuses["github_code_scanning"] = {"status": "unavailable", "code": "ALERT_PARSE_FAILED"}

        return findings
