import { createClient } from "@supabase/supabase-js";

export interface TrialApplication {
  name: string;
  shop_name: string;
  phone: string;
  city?: string;
  note?: string;
}

interface SubmitResult {
  success: boolean;
  error?: string;
  data?: any;
}

const supabaseUrl = process.env.NEXT_PUBLIC_SUPABASE_URL;
const supabaseAnonKey = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY;

let supabase: any = null;

if (supabaseUrl && supabaseAnonKey) {
  supabase = createClient(supabaseUrl, supabaseAnonKey);
}

export async function submitTrialApplication(
  application: TrialApplication
): Promise<SubmitResult> {
  try {
    // 如果没有配置Supabase，返回成功（用于开发环境）
    if (!supabase) {
      console.log("Supabase not configured, returning mock success");
      return {
        success: true,
        data: { id: Date.now(), ...application },
      };
    }

    // 插入到trial_applications表
    const { data, error } = await supabase
      .from("trial_applications")
      .insert([
        {
          name: application.name,
          shop_name: application.shop_name,
          phone: application.phone,
          city: application.city,
          note: application.note,
          created_at: new Date().toISOString(),
        },
      ])
      .select();

    if (error) {
      return {
        success: false,
        error: `数据库错误: ${error.message}`,
      };
    }

    return {
      success: true,
      data,
    };
  } catch (error) {
    const errorMessage = error instanceof Error ? error.message : "未知错误";
    return {
      success: false,
      error: `提交失败: ${errorMessage}`,
    };
  }
}
