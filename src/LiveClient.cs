using System;
using System.Text;
using System.Windows.Forms;
namespace OpenKK {
internal static class LiveClient{
    [STAThread] static int Main(string[] args){
#if LAUNCH
        try{
            string r=Wire.Ensure(true);
            var map=Wire.Parse(r);
            if(!(bool)map["ok"])throw new InvalidOperationException(Convert.ToString(map["error"]));
            return 0;
        }catch(Exception e){
            MessageBox.Show("启动或连接未完成。已有窗口若有对话框，请先处理。\n"+e.GetBaseException().Message+"\n日志位置 "+Wire.Home+@"\live.log","SB3U Live",MessageBoxButtons.OK,MessageBoxIcon.Warning);
            return 1;
        }
#else
        Console.OutputEncoding=new UTF8Encoding(false);Console.InputEncoding=new UTF8Encoding(false);
        try{
            string op=args.Length>0?args[0]:"status";
            string reply;
            if(op=="ensure"||op=="show")reply=Wire.Ensure(op=="show");
            else if(op=="request")reply=Wire.Request(Console.ReadLine(),4500,false);
            else if(op=="status"){
                if(!Wire.Running())reply=Wire.Json(new{ok=true,online=false});
                else reply=Wire.Request("{\"op\":\"status\"}",5000,false);
            }else throw new ArgumentException("Use status, ensure, show or request");
            Console.WriteLine(reply);return (bool)Wire.Parse(reply)["ok"]?0:1;
        }catch(Exception ex){Console.WriteLine(Wire.Err(ex));return 1;}
#endif
    }
}
}
