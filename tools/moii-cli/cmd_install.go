package main

import (
	"flag"
	"fmt"
	"os"
	"path/filepath"
	"strings"

	"github.com/8plusclaw/moii/moii-cli/internal/assets"
	"github.com/8plusclaw/moii/moii-cli/internal/docker"
	"github.com/8plusclaw/moii/moii-cli/internal/envsync"
	"github.com/8plusclaw/moii/moii-cli/internal/service"
)

const (
	defaultACRRegistry = "crpi-aqi0jpxzm0haz3mb.cn-chengdu.personal.cr.aliyuncs.com/moii"
	defaultACRUsername = "denghui0427"
	defaultImageTag    = "latest"
	defaultEnvFile     = ".env.production"
	defaultComposeFile = "docker-compose.yaml"
	serviceName        = "moii-cli"
	serviceDesc        = "墨一(MOOI) 店端常驻服务（自动检查更新 + 心跳上报）"
)

// blockingPromptInfo 给出已知必填变量的提示和示例值。
// 未知变量返回空字符串，promptVar 会要求用户必须填非空值。
func blockingPromptInfo(key string) (hint, example string) {
	switch key {
	case "FEE_API_HOST":
		return "上游计费 API 地址（不含 /api 路径）", "http://120.27.130.123:8010"
	}
	return "", ""
}

func runInstall(args []string) {
	var (
		site       string
		root       string
		envName    string
		composeNm  string
		skipSvc    bool
		watchEvery string
	)
	fs := parseFlags("install", args, func(fs *flag.FlagSet) {
		fs.StringVar(&site, "site", "default", "场地标识")
		fs.StringVar(&root, "root", ".", "项目根目录")
		fs.StringVar(&envName, "env", defaultEnvFile, "env 文件名")
		fs.StringVar(&composeNm, "compose", defaultComposeFile, "compose 文件名")
		fs.BoolVar(&skipSvc, "no-service", false, "不注册系统服务（仅一次性部署）")
		fs.StringVar(&watchEvery, "interval", "30m", "watch 检查间隔（注册到系统服务时使用）")
	})
	_ = fs

	rootAbs, err := filepath.Abs(root)
	must(err, "解析根目录")
	envPath := filepath.Join(rootAbs, envName)
	composePath := filepath.Join(rootAbs, composeNm)

	header("墨一(MOOI) 首次部署", site)

	// [1/6] 依赖
	step("[1/6]", "检查依赖...")
	must(docker.CheckInstalled(), "docker / docker compose")
	ok("docker / docker compose v2")

	// [2/6] 创建初始 env
	step("[2/6]", "配置 "+envName+"...")
	created, err := envsync.EnsureEnvFile(envPath, defaultACRRegistry, defaultACRUsername, defaultImageTag, site)
	must(err, "创建 env")
	if created {
		ok("创建 " + envPath)
	} else {
		warn(envPath + " 已存在，跳过创建")
	}

	// [3/6] env-sync 自动生成密钥
	step("[3/6]", "同步 env schema 并生成密钥...")
	if _, err := os.Stat(composePath); err != nil {
		// compose 文件不存在 → 写出嵌入的版本（店端只下载 .exe 的场景）
		if err := os.WriteFile(composePath, assets.DockerCompose, 0o644); err != nil {
			must(err, "写出嵌入的 docker-compose.yaml")
		}
		ok("写出嵌入的 docker-compose.yaml → " + composePath)
	}
	// 写出 compose 引用的 bind-mount 文件（postgres-init/, nginx/, ssrf_proxy/, volumes/sandbox/conf/）
	// 已存在的不覆盖
	wres, err := assets.WriteDeployFiles(rootAbs)
	must(err, "写出部署文件")
	if len(wres.Written) > 0 {
		ok(fmt.Sprintf("写出 %d 个部署文件（postgres-init / nginx / ssrf_proxy / sandbox conf）", len(wres.Written)))
	}
	if len(wres.Skipped) > 0 {
		warn(fmt.Sprintf("%d 个部署文件已存在，跳过覆盖", len(wres.Skipped)))
	}

	res, err := envsync.Sync(composePath, envPath, envsync.SyncOptions{FirstTime: true})
	must(err, "env-sync")
	// 只逐行打印重要项：自动生成的密钥 + 待填项；其他默认值汇总数量
	var autoGen, fixedDef, withDefault, optional, todo int
	for _, a := range res.Additions {
		switch {
		case strings.HasPrefix(a.Comment, "自动生成"):
			autoGen++
			ok(fmt.Sprintf("🔑 %s = %s （自动生成）", a.Key, redact(a.Value)))
		case a.Comment == "固定默认值":
			fixedDef++
		case strings.HasPrefix(a.Comment, "TODO"):
			todo++
			warn(fmt.Sprintf("%s 留空待填", a.Key))
		case strings.HasPrefix(a.Key, "#"):
			optional++
		default:
			withDefault++
		}
	}
	ok(fmt.Sprintf("追加 %d 个变量：%d 自动生成 / %d 固定默认 / %d compose 默认 / %d 可选项注释 / %d 待填",
		len(res.Additions), autoGen, fixedDef, withDefault, optional, todo))
	if len(res.Blocking) > 0 {
		fmt.Println()
		warn(fmt.Sprintf("以下 %d 个必填项需要你输入：", len(res.Blocking)))
		for _, n := range res.Blocking {
			hint, example := blockingPromptInfo(n)
			val := promptVar(n, hint, example)
			must(envsync.SetEnvVar(envPath, n, val), "写入 "+n)
			ok(fmt.Sprintf("已写入 %s = %s", n, val))
		}
	}

	// [4/6] docker login
	step("[4/6]", "登录 ACR...")
	regHost := splitHost(defaultACRRegistry)
	if docker.IsLoggedIn(defaultACRUsername) {
		ok("已登录")
	} else {
		fmt.Println("  请输入 ACR 密码（不会显示）：")
		must(docker.Login(regHost, defaultACRUsername), "docker login")
		ok("登录就绪")
	}

	// [5/6] pull + up
	step("[5/6]", "拉镜像 + 启动容器...")
	must(docker.ComposePull(composePath, envPath, docker.Services), "compose pull")
	must(docker.ComposeUp(composePath, envPath, docker.Services), "compose up")

	// [6/6] 注册系统服务
	step("[6/6]", "注册常驻服务...")
	if skipSvc {
		warn("跳过（--no-service）— 后续需手动跑 moii-cli watch")
	} else {
		exe, err := os.Executable()
		must(err, "获取自身路径")
		spec := service.Spec{
			Name:        serviceName,
			Description: serviceDesc,
			ExecPath:    exe,
			Args:        []string{"watch", "--root", rootAbs, "--env", envName, "--interval", watchEvery},
			WorkDir:     rootAbs,
			LogFile:     filepath.Join(rootAbs, "logs", "moii-cli.log"),
		}
		if err := service.Install(spec); err != nil {
			warn("系统服务注册失败：" + err.Error())
			fmt.Fprintln(os.Stderr, "    可手动跑: moii-cli watch --root", rootAbs)
		} else {
			ok("已注册 " + serviceName + "（开机自启 + 自动检查更新）")
		}
	}

	footer("部署完成", site)
	fmt.Println("  访问: http://127.0.0.1:8100/health")
	fmt.Println("  状态: moii-cli status")
	fmt.Println("  日志: docker compose logs -f langgraph-moii")
}
