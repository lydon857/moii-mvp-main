import { submitTrialApplication, type TrialApplication } from "@/lib/supabase";

export const runtime = "nodejs";

export async function POST(request: Request) {
  try {
    const body = await request.json();

    // 验证数据
    if (!body.name?.trim()) {
      return Response.json(
        { error: "请填写您的姓名" },
        { status: 400 }
      );
    }

    if (!body.shop_name?.trim()) {
      return Response.json(
        { error: "请填写网吧名称" },
        { status: 400 }
      );
    }

    if (!body.phone?.trim()) {
      return Response.json(
        { error: "请填写联系电话" },
        { status: 400 }
      );
    }

    // 电话格式验证
    const phoneRegex = /^1[3-9]\d{9}$/;
    if (!phoneRegex.test(body.phone)) {
      return Response.json(
        { error: "请输入有效的手机号码" },
        { status: 400 }
      );
    }

    // 提交数据
    const result = await submitTrialApplication({
      name: body.name.trim(),
      shop_name: body.shop_name.trim(),
      phone: body.phone.trim(),
      city: body.city?.trim(),
      note: body.note?.trim(),
    } as TrialApplication);

    if (result.success) {
      return Response.json({ success: true });
    } else {
      return Response.json(
        { error: result.error || "提交失败，请稍后重试" },
        { status: 500 }
      );
    }
  } catch (error) {
    console.error("API error:", error);
    return Response.json(
      { error: "服务器错误，请稍后重试" },
      { status: 500 }
    );
  }
}
