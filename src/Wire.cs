using System;
using System.IO;
using System.IO.Pipes;
using System.Security.AccessControl;
using System.Security.Principal;
using System.Security.Cryptography;
using System.Text;
using System.Diagnostics;
using System.Threading;
using System.Threading.Tasks;
using System.Runtime.InteropServices;
using System.Collections.Generic;
using System.Web.Script.Serialization;
namespace OpenKK {
internal static class Wire {
    internal const int MaxRequest=16384, MaxResponse=4194304;
    internal static readonly Encoding Utf8=new UTF8Encoding(false,true);
    internal static readonly string Home=Path.GetFullPath(Path.Combine(AppDomain.CurrentDomain.BaseDirectory,
#if LIVE_HOST
        ".."
#else
        "."
#endif
        )).TrimEnd('\\');
    internal static readonly string App=Path.Combine(Home,"runtime","SB3ULive.exe");
    internal static readonly int Session=Process.GetCurrentProcess().SessionId;
    internal static readonly SecurityIdentifier Sid=WindowsIdentity.GetCurrent().User;
    internal static readonly string Name="OpenKK.Live.v1."+Session+"."+Key();
    static string Key(){
        using(var sha=SHA256.Create())
            return BitConverter.ToString(sha.ComputeHash(Utf8.GetBytes(Sid.Value+"|"+Home.ToUpperInvariant()))).Replace("-","").Substring(0,32);
    }
    internal static NamedPipeServerStream Server(){
        var acl=new PipeSecurity();
        acl.SetAccessRuleProtection(true,false);
        acl.AddAccessRule(new PipeAccessRule(new SecurityIdentifier(WellKnownSidType.NetworkSid,null),PipeAccessRights.FullControl,AccessControlType.Deny));
        acl.AddAccessRule(new PipeAccessRule(Sid,PipeAccessRights.FullControl,AccessControlType.Allow));
        return new NamedPipeServerStream(Name,PipeDirection.InOut,1,PipeTransmissionMode.Byte,PipeOptions.Asynchronous,8192,8192,acl);
    }
    internal static string Json(object x){return new JavaScriptSerializer{MaxJsonLength=MaxResponse,RecursionLimit=32}.Serialize(x);}
    internal static Dictionary<string,object> Parse(string line){return new JavaScriptSerializer{MaxJsonLength=MaxResponse,RecursionLimit=32}.Deserialize<Dictionary<string,object>>(line);}
    internal static string Err(Exception x){return Json(new{ok=false,error=x.GetBaseException().Message});}
    static void Complete(Task task,int timeout){
        if(timeout<1||!task.Wait(timeout))throw new TimeoutException("Live timeout. Read status before trying again.");
    }
    static byte[] Get(Stream pipe,int count,Stopwatch sw,int timeout){
        var b=new byte[count];
        for(int pos=0;pos<count;){
            var task=pipe.ReadAsync(b,pos,count-pos);
            Complete(task,timeout-(int)sw.ElapsedMilliseconds);
            if(task.Result<=0)throw new EndOfStreamException();
            pos+=task.Result;
        }
        return b;
    }
    internal static string Read(Stream s,int max,int timeout){
        var sw=Stopwatch.StartNew();
        int length=BitConverter.ToInt32(Get(s,4,sw,timeout),0);
        if(length<1||length>max)throw new InvalidDataException("Invalid frame length");
        return Utf8.GetString(Get(s,length,sw,timeout));
    }
    internal static void Send(Stream s,string value,int max){
        byte[] b=Utf8.GetBytes(value);
        if(b.Length>max)throw new InvalidDataException("Response too large. Request a smaller page.");
        var frame=new byte[4+b.Length];
        BitConverter.GetBytes(b.Length).CopyTo(frame,0);b.CopyTo(frame,4);
        Complete(s.WriteAsync(frame,0,frame.Length),5000);
    }
    [DllImport("kernel32.dll",SetLastError=true)]
    static extern bool GetNamedPipeServerProcessId(Microsoft.Win32.SafeHandles.SafePipeHandle h,out int pid);
    [DllImport("user32.dll")] static extern bool AllowSetForegroundWindow(int pid);
    internal static string Request(string text,int wait,bool focus){
        using(var pipe=new NamedPipeClientStream(".",Name,PipeDirection.InOut,PipeOptions.Asynchronous,TokenImpersonationLevel.Identification)){
            pipe.Connect(wait);
            int pid;
            if(!GetNamedPipeServerProcessId(pipe.SafePipeHandle,out pid))throw new IOException("Unknown server");
            using(var p=Process.GetProcessById(pid)){
                if(p.SessionId!=Session||!string.Equals(App,p.MainModule.FileName,StringComparison.OrdinalIgnoreCase))
                    throw new IOException("Different SB3U Live installation or session");
            }
            if(focus)AllowSetForegroundWindow(pid);
            Send(pipe,text,MaxRequest);
            string answer=Read(pipe,MaxResponse,35000);
            try{pipe.WriteByte(1);}catch(IOException){}
            return answer;
        }
    }
    internal static bool Running(){
        Mutex m;
        if(!Mutex.TryOpenExisting(@"Local\"+Name+".instance",out m))return false;
        m.Dispose();return true;
    }
    internal static string Ensure(bool focus){
        using(var guard=new Mutex(false,@"Local\"+Name+".start")){
            bool owned=false;
            try {
                try{owned=guard.WaitOne(45000);}catch(AbandonedMutexException){owned=true;}
                if(!owned)throw new TimeoutException("Another launcher is waiting for startup");
                bool started=!Running();
                Process child=null;
                try{
                    if(started){
                        var psi=new ProcessStartInfo(App){WorkingDirectory=Path.GetDirectoryName(App),UseShellExecute=true};
                        child=Process.Start(psi);
                    }
                    string answer=Request(Json(new{op=focus?"focus":"status"}),30000,focus);
                    var obj=Parse(answer);obj["started"]=started;
                    return Json(obj);
                }finally{if(child!=null)child.Dispose();}
            }finally{if(owned)guard.ReleaseMutex();}
        }
    }
}
}
