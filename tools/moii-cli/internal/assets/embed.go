// Package assets 通过 //go:embed 把项目部署所需的静态文件打进二进制。
//
// docker-compose.yaml 由 build.sh 在构建前从项目根目录复制过来，
// 保证发版时 compose 与镜像同步。
//
// files/ 目录由 build.sh 在构建前从项目根目录同步：
//   - postgres-init/        : 首次启动建 moii 库 + 7 张表
//   - volumes/sandbox/conf/ : Dify sandbox 启动配置
//   - ssrf_proxy/           : Dify ssrf 代理模板
//   - nginx/                : Dify nginx 模板
package assets

import (
	"embed"
	_ "embed"
)

//go:embed docker-compose.yaml
var DockerCompose []byte

//go:embed all:files
var DeployFiles embed.FS
