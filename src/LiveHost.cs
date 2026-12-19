using System;
using System.Collections.Generic;
using System.Linq;
using System.Windows.Forms;
using System.IO;
using System.IO.Pipes;
using System.Text;
using System.Text.RegularExpressions;
using System.Reflection;
using System.Threading;
using System.Threading.Tasks;
using System.Diagnostics;
using SB3Utility;
namespace OpenKK {
internal static partial class AgentUi {
    static readonly string generation=Guid.NewGuid().ToString("N");
    static readonly int pid=Process.GetCurrentProcess().Id;
    static readonly string work=Path.Combine(Wire.Home,"Work");
    static ToolStripMenuItem live, pause, edit;
    static ToolStripMenuItem last;
    static readonly object logLock=new object();
    static int requests;
    static DateTime? previous;
    static volatile bool quit;
    static void TraceLive(string text){
        try{lock(logLock){
            var file=Path.Combine(Wire.Home,"live.log");
            if(File.Exists(file)&&new FileInfo(file).Length>1048576)File.Copy(file,file+".previous",true);
            bool append=!File.Exists(file)||new FileInfo(file).Length<=1048576;
            using(var f=new StreamWriter(file,append,Encoding.UTF8))
                f.WriteLine(DateTime.Now.ToString("s")+" "+pid+" "+text.Replace('\r',' ').Replace('\n',' '));
        }}catch{}
    }
    static void UpdateMenu(){
        live.Text=pause.Checked?"协作 · 已暂停":edit.Checked?"协作 · 可改名":"协作 · 浏览";
        edit.Enabled=!pause.Checked;
        last.Text=previous.HasValue?"最近请求  "+previous.Value.ToString("HH:mm:ss")+"   ·   "+requests+" 次":"等待客户端连接";
    }
    static void Menu(){
        live=new ToolStripMenuItem();
        pause=new ToolStripMenuItem("暂停 Agent 操作"){CheckOnClick=true};
        edit=new ToolStripMenuItem("允许 Agent 为已选材质改名（仅工作副本）"){CheckOnClick=true};
        last=new ToolStripMenuItem(){Enabled=false};
        live.DropDownItems.Add(new ToolStripMenuItem("SB3U Live   ·   PID "+pid){Enabled=false});
        live.DropDownItems.Add(last);
        live.DropDownItems.Add(new ToolStripSeparator());
        live.DropDownItems.Add(pause);live.DropDownItems.Add(edit);
        pause.CheckedChanged+=delegate{edit.Checked=false;UpdateMenu();};
        edit.CheckedChanged+=delegate{UpdateMenu();};
        var folder=new ToolStripMenuItem("打开协作副本目录");
        folder.Click+=delegate{Process.Start(new ProcessStartInfo(work){UseShellExecute=true});};
        live.DropDownItems.Add(folder);
        root.MenuStrip.Items.Add(live);
        root.Text="SB3U Live  ·  "+root.Text;
        UpdateMenu();
    }
    static string FormPath(Form f){
        try{
            if(f.GetType().Name=="FormUnity3d")return ((dynamic)f).Editor.Parser.FilePath;
            if(f.GetType().Name=="FormAnimator"){
                var fi=f.GetType().GetField("unityEditor",BindingFlags.Instance|BindingFlags.NonPublic);
                if(fi!=null)return ((dynamic)fi.GetValue(f)).Parser.FilePath;
            }
        }catch{}
        return null;
    }
    static Form Doc(Dictionary<string,object> q){
        long id=Int(q,"window",-1);
        var result=Documents().FirstOrDefault(x=>!x.IsDisposed&&Id(x)==id);
        if(result==null)throw new InvalidOperationException("Unknown window. Read live status again.");
        return result;
    }
    static readonly string[] lists={"animatorsList","listViewMesh","listViewMaterial","listViewTexture","treeViewObjectTree","tabControlAssets","tabControlLists"};
    static object Status(){
        var docs=new List<object>();
        if(!pause.Checked)foreach(var f in Documents().Where(v=>v!=null&&!v.IsDisposed)){
            var sel=new Dictionary<string,int[]>();
            var names=new Dictionary<string,string[]>();
            foreach(string n in lists)foreach(var l in f.Controls.Find(n,true).OfType<ListView>()){
                sel[n]=l.SelectedIndices.Cast<int>().Take(30).ToArray();
                names[n]=l.SelectedItems.Cast<ListViewItem>().Take(30).Select(r=>Short(r.Text)).ToArray();
            }
            docs.Add(new{id=Id(f),type=f.GetType().Name,text=f.Text,path=FormPath(f),dirty=Dirty(f),selection=sel,selectedNames=names});
        }
        return new{online=true,pid=pid,instance=generation,version=Gui.Version,visible=root.Visible,
            paused=pause.Checked,renameEnabled=edit.Checked,requests=requests,windowTitle=root.Text,
            modal=Application.OpenForms.Cast<Form>().Any(f=>f.Modal&&f.Visible),documents=docs};
    }
    static void Activate(Form f){
        if(f is WeifenLuo.WinFormsUI.Docking.DockContent)((WeifenLuo.WinFormsUI.Docking.DockContent)f).Activate();
        else f.Activate();
    }
    static string WorkPath(string path){
        if(string.IsNullOrEmpty(path))throw new InvalidOperationException("No work file");
        string abs=Path.GetFullPath(path);
        if(!abs.StartsWith(work+"\\",StringComparison.OrdinalIgnoreCase))throw new InvalidOperationException("Only Live/Work copies allowed");
        var rel=abs.Substring(work.Length+1);
        if(!Regex.IsMatch(rel,@"\A[A-Za-z][A-Za-z0-9_-]{0,39}\\abdata\\chara\\[A-Za-z0-9_.-]{1,100}\.unity3d\z",RegexOptions.IgnoreCase))
            throw new InvalidDataException("Use a staged .unity3d in Work/<job>/abdata/chara");
        for(string item=abs;item!=null;item=Path.GetDirectoryName(item)){
            if((File.GetAttributes(item)&FileAttributes.ReparsePoint)!=0)throw new InvalidDataException("Redirected path blocked");
            if(string.Equals(item,work,StringComparison.OrdinalIgnoreCase))break;
        }
        return abs;
    }
    static object OpenCopy(Dictionary<string,object> q){
        string path=WorkPath(Get(q,"path"));
        Func<Form> lookup=()=>Documents().FirstOrDefault(f=>!f.IsDisposed&&f.GetType().Name=="FormUnity3d"&&string.Equals(FormPath(f),path,StringComparison.OrdinalIgnoreCase));
        var existing=lookup();
        if(existing==null){
            MDIParent.OpenFile(path);
        }
        var doc=existing??lookup();
        if(doc==null)throw new InvalidDataException("SB3U did not open this work file.");
        Activate(doc);
        return new{window=Id(doc),path=path,reused=existing!=null,dirty=Dirty(doc)};
    }
    static object Container(Dictionary<string,object> q){
        var f=Doc(q);string key=Get(q,"key");
        if(f.GetType().Name!="FormUnity3d")throw new ArgumentException("Choose a FormUnity3d window");
        var list=f.Controls.Find("animatorsList",true).OfType<ListView>().Single();
        var rows=list.Items.Cast<ListViewItem>().Where(r=>string.Equals(key,r.Text,StringComparison.OrdinalIgnoreCase)).ToArray();
        if(rows.Length!=1)throw new InvalidDataException("Container is missing or ambiguous. Read animatorsList.");
        Activate(f);list.CreateControl();
        list.SelectedIndices.Clear();rows[0].Selected=true;
        if(list.SelectedItems.Count!=1)throw new InvalidOperationException("Cannot select the specified container");
        var opened=(System.Collections.IEnumerable)((dynamic)f).OpenAnimatorsList();
        var doc=opened.Cast<Form>().Single();
        Activate(doc);
        return new{window=Id(doc),type=doc.GetType().Name,text=doc.Text,path=FormPath(doc),dirty=Dirty(doc)};
    }
    static object Browse(Dictionary<string,object> q,string op){
        Form f=Doc(q);string n=Get(q,"name");
        if(!lists.Contains(n))throw new ArgumentException("Unknown list");
        var c=f.Controls.Find(n,true).SingleOrDefault();
        if(c==null)throw new ArgumentException("No such list in this window");
        if(op=="items"){
            if(Int(q,"first",0)<0||Int(q,"limit",50)<1||Int(q,"limit",50)>200)throw new ArgumentException("Invalid pagination");
            if(c is TabControl){
                var tabs=(TabControl)c;
                return new{total=tabs.TabCount,rows=tabs.TabPages.Cast<TabPage>().Select((page,i)=>new{index=i,text=page.Text,selected=i==tabs.SelectedIndex}).Skip(Int(q,"first",0)).Take(Int(q,"limit",50)).ToArray()};
            }
            return Items(c,q);
        }
        Activate(f);
        if(c is ListView){
            var list=(ListView)c;
            int i=Int(q,"index");
            if(i<0||i>=list.Items.Count)throw new ArgumentException("Selection out of range");
            var row=list.Items[i];
            if(q.ContainsKey("expected")&&row.Text!=Get(q,"expected"))throw new InvalidOperationException("Selection changed");
            var tab=c.Parent;
            while(tab!=null&&!(tab is TabPage))tab=tab.Parent;
            if(tab is TabPage&&tab.Parent is TabControl)((TabControl)tab.Parent).SelectedTab=(TabPage)tab;
            list.SelectedIndices.Clear();row.Selected=true;row.Focused=true;row.EnsureVisible();
            if(!row.Selected)throw new InvalidOperationException("List selection did not persist");
            return new{window=Id(f),index=i,name=n,text=row.Text,selected=true};
        }
        if(c is TreeView){
            var tree=(TreeView)c;var node=Node(tree,Get(q,"path"));tree.SelectedNode=node;node.EnsureVisible();
            return new{window=Id(f),text=node.Text,selected=tree.SelectedNode==node};
        }
        if(c is TabControl){
            var tc=(TabControl)c;int i=Int(q,"index");if(i<0||i>=tc.TabCount)throw new ArgumentException("Tab out of range");
            tc.SelectedIndex=i;return new{window=Id(f),index=i,text=tc.SelectedTab.Text};
        }
        throw new InvalidOperationException("Unsupported control");
    }
    static object Rename(Dictionary<string,object> q){
        if(!edit.Checked)throw new InvalidOperationException("Enable material rename in the Live menu first.");
        var f=Doc(q);
        if(f.GetType().Name!="FormAnimator")throw new InvalidOperationException("Choose a FormAnimator");
        var path=WorkPath(FormPath(f));
        var list=f.Controls.Find("listViewMaterial",true).OfType<ListView>().Single();
        int i=Int(q,"index");
        string old=Get(q,"expected"),next=Get(q,"value");
        if(i<0||list.SelectedItems.Count!=1||list.SelectedItems[0].Index!=i||list.Items[i].Text!=old)
            throw new InvalidOperationException("Material selection or name changed. Read it again.");
        if(!Regex.IsMatch(next,@"\A[\p{L}\p{N} _.-]{1,64}\z")||next.Trim()!=next||next==old)
            throw new ArgumentException("Specify a distinct simple name of 1-64 characters");
        if(list.Items.Cast<ListViewItem>().Any(v=>string.Equals(v.Text,next,StringComparison.OrdinalIgnoreCase)))throw new InvalidOperationException("Name already in use");
        var flags=BindingFlags.Instance|BindingFlags.NonPublic;
        int id=(int)list.SelectedItems[0].Tag;
        var box=f.Controls.Find("textBoxMatName",true).Single();
        dynamic mat=((dynamic)f).Editor.Materials[id];
        if((int)f.GetType().GetField("loadedMaterial",flags).GetValue(f)!=id||box.Text!=old||(string)mat.m_Name!=old)
            throw new InvalidOperationException("Material editor is not synchronized");
        var handler=f.GetType().GetMethod("textBoxMatName_AfterEditTextChanged",flags);
        if(handler==null)throw new InvalidOperationException("Missing SB3U material editor");
        box.Text=next;
        handler.Invoke(f,new object[]{box,EventArgs.Empty});
        if((string)mat.m_Name!=next||!list.Items.Cast<ListViewItem>().Any(v=>(int)v.Tag==id&&v.Text==next)||!Dirty(f))
            throw new InvalidOperationException("Edit not confirmed. Inspect the window before making further changes.");
        return new{window=Id(f),path=path,prior=old,current=next,dirty=true,saved=false};
    }
    static object DispatchLive(Dictionary<string,object> q){
        string op=Get(q,"op");
        previous=DateTime.Now;requests++;UpdateMenu();
        if(op=="status")return Status();
        if(op=="focus"){
            if(root.WindowState==FormWindowState.Minimized)root.WindowState=FormWindowState.Normal;
            root.Show();root.BringToFront();root.Activate();return Status();
        }
        if(Get(q,"instance","")!=generation)throw new InvalidOperationException("Instance changed. Query status before continuing.");
        if(pause.Checked)throw new InvalidOperationException("Paused in the Live menu");
        if(Application.OpenForms.Cast<Form>().Any(f=>f.Modal&&f.Visible))throw new InvalidOperationException("Resolve the dialog in SB3U first");
        switch(op){
            case "open":return OpenCopy(q);
            case "container":return Container(q);
            case "items":case "select":return Browse(q,op);
            case "activate":var f=Doc(q);Activate(f);return new{window=Id(f),text=f.Text};
            case "rename-material":return Rename(q);
            default:throw new ArgumentException("Unsupported Live command");
        }
    }
    static string HandleLive(string text){
        var q=Wire.Parse(text);string op=Get(q,"op");
        var tcs=new TaskCompletionSource<string>();
        int dispatched=0;
        root.BeginInvoke((Action)delegate{
            if(Interlocked.CompareExchange(ref dispatched,1,0)!=0)return;
            try{
                var r=DispatchLive(q);
                tcs.TrySetResult(Wire.Json(new{ok=true,online=true,pid=pid,instance=generation,result=r}));
                if(op!="status"&&op!="items")TraceLive(op+" ok");
            }catch(Exception e){TraceLive(op+" rejected "+e.GetBaseException().Message);tcs.TrySetResult(Wire.Err(e));}
        });
        if(!tcs.Task.Wait(29000)){
            if(Interlocked.CompareExchange(ref dispatched,2,0)==0)throw new TimeoutException("Busy. Queued command cancelled.");
            throw new TimeoutException("Action in progress. Read status before retrying.");
        }
        return tcs.Task.Result;
    }
    static void Loop(){
        while(!quit){
            try{
                using(var pipe=Wire.Server()){
                    while(!quit){
                        pipe.WaitForConnection();
                        try{
                            string answer;
                            try{answer=HandleLive(Wire.Read(pipe,Wire.MaxRequest,3500));}
                            catch(TimeoutException e){Wire.Send(pipe,Wire.Err(e),Wire.MaxResponse);break;}
                            catch(Exception e){answer=Wire.Err(e);}
                            Wire.Send(pipe,answer,Wire.MaxResponse);
                            byte[] ack=new byte[1];
                            if(!pipe.ReadAsync(ack,0,1).Wait(2000))break;
                        }catch(Exception e){TraceLive("connection "+e.GetBaseException().Message);break;}
                        finally{try{pipe.Disconnect();}catch(InvalidOperationException){}}
                    }
                }
            }catch(Exception ex){TraceLive("listener "+ex.GetBaseException().Message);Thread.Sleep(200);}
        }
    }
    [STAThread] public static int Main(string[] args){
        bool first;
        using(var mutex=new Mutex(true,@"Local\"+Wire.Name+".instance",out first)){
            if(!first){
                try{Wire.Request("{\"op\":\"focus\"}",20000,true);return 0;}catch{return 2;}
            }
            try{
                Directory.SetCurrentDirectory(AppDomain.CurrentDomain.BaseDirectory);
                Directory.CreateDirectory(work);
                var tmp=Path.Combine(Wire.Home,"Temp");Directory.CreateDirectory(tmp);
                Environment.SetEnvironmentVariable("TEMP",tmp);
                Environment.SetEnvironmentVariable("TMP",tmp);
                output=TextWriter.Null;
                Application.SetCompatibleTextRenderingDefault(false);
                Application.SetUnhandledExceptionMode(UnhandledExceptionMode.CatchException);
                Application.ThreadException+=delegate(object o,ThreadExceptionEventArgs e){TraceLive("UI "+e.Exception);};
                Report.Log+=ReportLine;
                root=new MDIParent(false);
                root.Shown+=delegate{
                    Menu();
                    TraceLive("ready "+generation);
                    new Thread(Loop){IsBackground=true,Name="SB3U Live IPC"}.Start();
                };
                Application.Run(root);
                quit=true;TraceLive("closed");return 0;
            }catch(Exception ex){TraceLive("fatal "+ex);return 1;}
            finally{mutex.ReleaseMutex();}
        }
    }
}
}
