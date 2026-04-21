package main

import (
	"flag"
	"fmt"
	"os"
)

const Version = "0.1.0"

// BuildTime 由 build.sh 通过 -ldflags "-X main.BuildTime=..." 注入。
var BuildTime = "dev"

const usage = `moii-cli — 墨一(MOOI) 店端一体化工具

用法:
  moii-cli <command> [options]

命令:
  install    首次部署：生成密钥 + docker login + pull + up + 注册系统服务（开机自启 + 自动更新）
  update     一次性更新（拉新版镜像 + 滚动重启），可被 watch 调用
  watch      常驻进程：定时检查 ACR + 自动 pull/重启 + 心跳上报（由 install 注册为系统服务，不需手动跑）
  status     查看本店当前状态（容器健康 / 镜像版本 / 最近更新时间）
  doctor     诊断（依赖检查 / 网络连通 / 配置完整性）
  version    打印版本号

示例:
  moii-cli install --site 万象城店
  moii-cli update --tag v0.3.11
  moii-cli watch --interval 30m
  moii-cli status
  moii-cli doctor

更多帮助: moii-cli <command> -h
`

func main() {
	if len(os.Args) < 2 {
		fmt.Print(usage)
		os.Exit(0)
	}

	cmd := os.Args[1]
	args := os.Args[2:]

	switch cmd {
	case "install":
		runInstall(args)
	case "update":
		runUpdate(args)
	case "watch":
		runWatch(args)
	case "status":
		runStatus(args)
	case "doctor":
		runDoctor(args)
	case "version", "-v", "--version":
		fmt.Printf("moii-cli %s (built %s)\n", Version, BuildTime)
	case "help", "-h", "--help":
		fmt.Print(usage)
	default:
		fmt.Fprintf(os.Stderr, "未知命令: %s\n\n", cmd)
		fmt.Fprint(os.Stderr, usage)
		os.Exit(1)
	}
}

// 给所有 subcommand 提供统一的 flag 解析
func parseFlags(name string, args []string, register func(*flag.FlagSet)) *flag.FlagSet {
	fs := flag.NewFlagSet(name, flag.ExitOnError)
	register(fs)
	_ = fs.Parse(args)
	return fs
}
