// Package envsync 跨平台 env schema 同步：以 docker-compose.yaml 为权威来源。
package envsync

import (
	"crypto/rand"
	"encoding/hex"
	"fmt"
	"math/big"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strings"
)

// VarSpec 描述一个 env 变量在 compose 里的形态。
type VarSpec struct {
	Name     string
	Required bool   // ${VAR:?required-msg}
	Default  string // ${VAR:-default}
	HasDef   bool
}

// Schema 解析结果：从 compose 文件中抽出的所有 ${VAR}。
type Schema map[string]*VarSpec

// EnvFile 读取的 .env 内容。
type EnvFile map[string]string

// AutoGenKeys 必须帮用户生成强随机值的密钥（即使 compose 里写了 :-default 也强制覆盖）。
var AutoGenKeys = map[string]func() string{
	"DB_PASSWORD":                  func() string { return password(24) },
	"REDIS_PASSWORD":               func() string { return password(24) },
	"PGVECTOR_PASSWORD":            func() string { return password(24) },
	"PGVECTO_RS_PASSWORD":          func() string { return password(24) },
	"PGVECTOR_POSTGRES_PASSWORD":   func() string { return password(24) },
	"LANGGRAPH_API_TOKEN":          func() string { return hexBytes(32) },
	"SECRET_KEY":                   func() string { return "sk-" + hexBytes(32) },
	// Dify 内部鉴权 key — plugin_daemon ↔ dify-api 共享密钥，避免跨环境复用同一默认值
	"PLUGIN_DAEMON_KEY":        func() string { return hexBytes(32) },
	"PLUGIN_DIFY_INNER_API_KEY": func() string { return hexBytes(32) },
	"INIT_PASSWORD":                func() string { return password(16) },
	"LANGFUSE_DB_PASSWORD":         func() string { return password(24) },
	"LANGFUSE_SALT":                func() string { return hexBytes(16) },
	"LANGFUSE_NEXTAUTH_SECRET":     func() string { return hexBytes(32) },
	"LANGFUSE_MINIO_ROOT_PASSWORD": func() string { return password(24) },
	"LANGFUSE_CLICKHOUSE_PASSWORD": func() string { return password(24) },
	"LANGFUSE_REDIS_PASSWORD":      func() string { return password(24) },
	// Langfuse 要求 ENCRYPTION_KEY 必须是 64 字符 hex（32 字节）
	"LANGFUSE_ENCRYPTION_KEY": func() string { return hexBytes(32) },
}

// FixedDefaults 用户名类（非密钥）必填项的固定默认值。
var FixedDefaults = map[string]string{
	"LANGFUSE_MINIO_ROOT_USER": "minio-admin",
}

const passwordAlphabet = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"

func password(length int) string {
	max := big.NewInt(int64(len(passwordAlphabet)))
	b := make([]byte, length)
	for i := 0; i < length; i++ {
		n, err := rand.Int(rand.Reader, max)
		if err != nil {
			panic(fmt.Sprintf("crypto/rand failed: %v", err))
		}
		b[i] = passwordAlphabet[n.Int64()]
	}
	return string(b)
}

func hexBytes(n int) string {
	b := make([]byte, n)
	if _, err := rand.Read(b); err != nil {
		panic(fmt.Sprintf("crypto/rand failed: %v", err))
	}
	return hex.EncodeToString(b)
}

// 三种格式：${VAR} / ${VAR:-default} / ${VAR:?required-msg}
var refPattern = regexp.MustCompile(`\$\{([A-Z_][A-Z0-9_]*)(:-([^}]*)|:\?([^}]*))?\}`)

// ParseCompose 解析 docker-compose.yaml 抽出 schema。
func ParseCompose(path string) (Schema, error) {
	data, err := os.ReadFile(path)
	if err != nil {
		return nil, fmt.Errorf("read compose: %w", err)
	}
	schema := Schema{}
	for _, m := range refPattern.FindAllStringSubmatch(string(data), -1) {
		name := m[1]
		spec, ok := schema[name]
		if !ok {
			spec = &VarSpec{Name: name}
			schema[name] = spec
		}
		// :?required-msg
		if m[4] != "" {
			spec.Required = true
		}
		// :-default
		if m[3] != "" && !spec.HasDef {
			spec.Default = m[3]
			spec.HasDef = true
		}
	}
	return schema, nil
}

var envLinePattern = regexp.MustCompile(`^[A-Z_][A-Z0-9_]*$`)

// ParseEnvFile 读 .env，返回 {KEY: value}（保留原始大小写、忽略注释）。
func ParseEnvFile(path string) (EnvFile, error) {
	out := EnvFile{}
	data, err := os.ReadFile(path)
	if os.IsNotExist(err) {
		return out, nil
	}
	if err != nil {
		return nil, fmt.Errorf("read env: %w", err)
	}
	for _, raw := range strings.Split(string(data), "\n") {
		line := strings.TrimSpace(raw)
		if line == "" || strings.HasPrefix(line, "#") {
			continue
		}
		idx := strings.IndexByte(line, '=')
		if idx < 0 {
			continue
		}
		k := line[:idx]
		v := line[idx+1:]
		if envLinePattern.MatchString(k) {
			out[k] = v
		}
	}
	return out, nil
}

// Diff 返回 (缺失必填, 缺失可选有默认, 缺失可选无默认)。
type DiffResult struct {
	MissingRequired      []string
	MissingWithDefault   []missingDefault
	MissingNoDefault     []string
}

type missingDefault struct {
	Name    string
	Default string
}

func Diff(schema Schema, env EnvFile) DiffResult {
	out := DiffResult{}
	names := make([]string, 0, len(schema))
	for name := range schema {
		names = append(names, name)
	}
	sort.Strings(names)
	for _, name := range names {
		if _, ok := env[name]; ok {
			continue
		}
		spec := schema[name]
		switch {
		case spec.Required:
			out.MissingRequired = append(out.MissingRequired, name)
		case spec.HasDef:
			out.MissingWithDefault = append(out.MissingWithDefault, missingDefault{Name: name, Default: spec.Default})
		default:
			out.MissingNoDefault = append(out.MissingNoDefault, name)
		}
	}
	return out
}

// Addition 表示要追加到 .env 的一行。
type Addition struct {
	Key     string // 以 # 开头表示注释行
	Value   string
	Comment string // 行前注释；为空则不写
}

// SyncOptions 控制 Sync 行为。
type SyncOptions struct {
	FirstTime bool // 首装模式：缺失项也尝试自动生成
	CheckOnly bool // 不写盘，只返回结果
}

// SyncResult 同步结果摘要。
type SyncResult struct {
	Diff           DiffResult
	Additions      []Addition
	Blocking       []string // 仍需手动填的必填项（不在 AutoGenKeys 里）
	Wrote          bool     // 是否实际写盘
}

// Sync 完整同步流程。返回的 Blocking 非空时，调用方应提示用户手动填值。
func Sync(composePath, envPath string, opts SyncOptions) (*SyncResult, error) {
	schema, err := ParseCompose(composePath)
	if err != nil {
		return nil, err
	}
	env, err := ParseEnvFile(envPath)
	if err != nil {
		return nil, err
	}
	diff := Diff(schema, env)
	res := &SyncResult{Diff: diff}

	// 必填项：AUTO_GEN_KEYS 自动生成 / FixedDefaults 用预设值 / 否则留空待填
	for _, name := range diff.MissingRequired {
		if gen, ok := AutoGenKeys[name]; ok {
			res.Additions = append(res.Additions, Addition{Key: name, Value: gen(), Comment: "自动生成"})
		} else if v, ok := FixedDefaults[name]; ok {
			res.Additions = append(res.Additions, Addition{Key: name, Value: v, Comment: "固定默认值"})
		} else {
			res.Additions = append(res.Additions, Addition{Key: name, Value: "", Comment: "TODO: 必填，请手动填值"})
			res.Blocking = append(res.Blocking, name)
		}
	}

	// 可选有默认值：AUTO_GEN_KEYS 强制覆盖（修 P1 安全 bug）
	for _, md := range diff.MissingWithDefault {
		if gen, ok := AutoGenKeys[md.Name]; ok {
			res.Additions = append(res.Additions, Addition{
				Key: md.Name, Value: gen(),
				Comment: "自动生成（覆盖 compose 默认值，避免使用弱默认）",
			})
		} else {
			res.Additions = append(res.Additions, Addition{Key: md.Name, Value: md.Default})
		}
	}

	// 可选无默认值：AUTO_GEN_KEYS 也生成；其他注释掉留待启用
	for _, name := range diff.MissingNoDefault {
		if gen, ok := AutoGenKeys[name]; ok {
			res.Additions = append(res.Additions, Addition{Key: name, Value: gen(), Comment: "自动生成"})
		} else {
			res.Additions = append(res.Additions, Addition{Key: "# " + name, Value: "", Comment: "按需启用"})
		}
	}

	if opts.CheckOnly || len(res.Additions) == 0 {
		return res, nil
	}

	if err := appendToEnv(envPath, res.Additions); err != nil {
		return nil, err
	}
	res.Wrote = true
	return res, nil
}

func appendToEnv(envPath string, adds []Addition) error {
	if len(adds) == 0 {
		return nil
	}
	if err := os.MkdirAll(filepath.Dir(envPath), 0o755); err != nil {
		return err
	}
	var b strings.Builder
	b.WriteString("\n# ── moii-cli 自动追加（如有 TODO 需手动填值后重启）─────────\n")
	for _, a := range adds {
		if a.Comment != "" {
			b.WriteString("# ")
			b.WriteString(a.Comment)
			b.WriteByte('\n')
		}
		b.WriteString(a.Key)
		b.WriteByte('=')
		b.WriteString(a.Value)
		b.WriteByte('\n')
	}
	b.WriteByte('\n')

	f, err := os.OpenFile(envPath, os.O_APPEND|os.O_CREATE|os.O_WRONLY, 0o600)
	if err != nil {
		return err
	}
	defer f.Close()
	_, err = f.WriteString(b.String())
	return err
}

// SetEnvVar 在 .env 文件中将 KEY 的值更新为 value。
// 若该 KEY 已存在（无论是否被注释为 TODO），就地替换该行；
// 若不存在，追加到文件末尾。
func SetEnvVar(envPath, key, value string) error {
	data, err := os.ReadFile(envPath)
	if err != nil {
		return fmt.Errorf("read env: %w", err)
	}
	lines := strings.Split(string(data), "\n")
	prefix := key + "="
	replaced := false
	for i, raw := range lines {
		trimmed := strings.TrimSpace(raw)
		if strings.HasPrefix(trimmed, prefix) {
			lines[i] = prefix + value
			replaced = true
			break
		}
	}
	if !replaced {
		lines = append(lines, prefix+value)
	}
	return os.WriteFile(envPath, []byte(strings.Join(lines, "\n")), 0o600)
}

// EnsureEnvFile 创建带 ACR 头部的初始 .env（若不存在）。
func EnsureEnvFile(envPath, acrRegistry, acrUsername, imageTag, site string) (created bool, err error) {
	if _, err := os.Stat(envPath); err == nil {
		return false, nil
	}
	if err := os.MkdirAll(filepath.Dir(envPath), 0o755); err != nil {
		return false, err
	}
	header := fmt.Sprintf(`# 由 moii-cli install 创建
# 场地: %s

# ── ACR 镜像源（所有店共用）──
ACR_REGISTRY=%s
ACR_USERNAME=%s
IMAGE_TAG=%s
`, site, acrRegistry, acrUsername, imageTag)
	return true, os.WriteFile(envPath, []byte(header), 0o600)
}
