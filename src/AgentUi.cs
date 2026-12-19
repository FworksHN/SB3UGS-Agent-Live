using System;
using System.Collections;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Runtime.CompilerServices;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using SB3Utility;

namespace OpenKK {
internal static partial class AgentUi {
  static bool hidden;
  static bool readOnly;
  static object OpenContainer(Dictionary<string,object> q){
    string key=Get(q,"key");
    int requested=Int(q,"window");
    var docs=Documents().Where(f=>f.GetType().FullName=="UnityPlugin.FormUnity3d"&&(requested<0||requested==Id(f))).ToArray();
    if(docs.Length!=1)throw new ArgumentException("Provide a unique FormUnity3d window ID");
    dynamic view=docs[0];dynamic cabinet=view.Editor.Parser.Cabinet;
    long rootId=0;int matches=0;
    foreach(dynamic item in cabinet.Bundle.m_Container){
      if(!string.Equals((string)item.Key,key,StringComparison.OrdinalIgnoreCase))continue;
      if(item.Value.asset.m_FileID!=0)throw new InvalidOperationException("External container not supported");
      rootId=item.Value.asset.m_PathID;matches++;
    }
    if(matches!=1||rootId==0)throw new ArgumentException("Expected exactly one local container: "+key);
    int index=-1;string name=null;
    for(int i=0;i<cabinet.Components.Count;i++){
      dynamic c=cabinet.Components[i];
      if(c.pathID==rootId){
        if(c.classID2.ToString()!="GameObject")throw new ArgumentException("Container is not a GameObject");
        index=i;break;
      }
    }
    if(index<0)throw new InvalidOperationException("Container root not found");
    var list=docs[0].Controls.Find("animatorsList",true).OfType<ListView>().Single();
    var rows=list.Items.Cast<ListViewItem>().Where(item=>string.Equals(item.Text,key,StringComparison.OrdinalIgnoreCase)).ToArray();
    if(rows.Length==1){list.SelectedIndices.Clear();rows[0].Selected=true;name=rows[0].Text;}
    Form child=(Form)view.OpenAnimator(index,true);
    if(child==null)throw new InvalidOperationException("OpenAnimator did not return a window");
    return new{window=Id(child),type=child.GetType().Name,text=child.Text,assetIndex=index,gameObject=rootId,selected=name};
  }
  static object Exec(Dictionary<string,object> q){
    string op=Get(q,"op");
    if(readOnly&&!(new[]{"hello","forms","snapshot","documents","variables","log","open","open-container","items","select","close","exit"}).Contains(op))
      throw new InvalidOperationException("Read-only mode blocks "+op+"");
    switch(op){
      case "open-container":return OpenContainer(q);
      case "hello":return new{version=Gui.Version,pid=Process.GetCurrentProcess().Id,hidden=hidden,readOnly=readOnly,functions=PluginManager.Functions.Values.Sum(a=>a.Count),plugins=PluginManager.Plugins.Keys.ToArray()};
      case "forms":return Application.OpenForms.Cast<Form>().Select(f=>new{id=Id(f),name=f.Name,type=f.GetType().Name,text=f.Text,modal=f.Modal}).ToArray();
      case "snapshot":return Walk();
      case "variables":return Gui.Scripting.Variables.ToDictionary(k=>k.Key,v=>v.Value==null?null:v.Value.GetType().FullName);
      case "log":lock(sync){return log.ToArray();}
      case "open":{
        var path=Path.GetFullPath(Get(q,"path"));
        if(!File.Exists(path))throw new FileNotFoundException(path);
        if(readOnly&&!string.Equals(Path.GetExtension(path),".unity3d",StringComparison.OrdinalIgnoreCase))throw new ArgumentException("Read-only mode opens .unity3d documents only");
        var opened=MDIParent.OpenFile(path);
        if(opened==null||!opened.Any(x=>x!=null))throw new InvalidOperationException("No file handler succeeded; inspect log");
        return opened.Select(x=>x==null?null:x.GetType().FullName).ToArray();
      }
      case "documents":return Documents().Select(f=>new{id=Id(f),text=f.Text,type=f.GetType().Name,dirty=Dirty(f)}).ToArray();
      case "close":{
        var doc=Documents().Single(f=>Id(f)==Int(q,"window"));
        if(Dirty(doc))throw new InvalidOperationException("Save the document before closing");
        doc.Close();
        foreach(var pair in root.DockContents)pair.Value.RemoveAll(x=>x.IsDisposed);
        if(!doc.IsDisposed)throw new InvalidOperationException("Document close cancelled");
        return new{closed=true};
      }
      case "exit":
        if(Documents().Any(Dirty))throw new InvalidOperationException("Save edited documents before exiting");
        root.BeginInvoke((Action)Shutdown);return new{closeRequested=true};
    }
    var e=Find(q);object c=e.target;
    if(op=="items")return Items(c,q);
    if(!e.enabled)throw new InvalidOperationException("Control disabled");
    if(readOnly&&op=="select"&&!(new[]{"animatorsList","listViewMesh","listViewMaterial","listViewTexture","treeViewObjectTree","tabControlAssets","tabControlLists"}).Contains(e.name))throw new InvalidOperationException("Selection disabled for this control in read-only mode");
    switch(op){
      case "select":{
        int i=Int(q,"index");
        if(c is ComboBox)((ComboBox)c).SelectedIndex=i;
        else if(c is ListBox)((ListBox)c).SelectedIndex=i;
        else if(c is TabControl)((TabControl)c).SelectedIndex=i;
        else if(c is TreeView){
          var t=(TreeView)c;t.SelectedNode=Node(t,Get(q,"path"));
          if(t.SelectedNode!=null&&Bool(q,"expand"))t.SelectedNode.Expand();
        }else if(c is ListView){
          var v=(ListView)c;if(i<-1||i>=v.Items.Count)throw new ArgumentOutOfRangeException("index");
          if(!Bool(q,"append"))v.SelectedIndices.Clear();if(i>=0)v.Items[i].Selected=true;
        }else throw new ArgumentException("select expects a list, tree, combo box or tab control");
        break;
      }
      default:throw new ArgumentException("Unsupported action "+op);
    }
    return new{control=e.id,dispatched=true};
  }
  static void Handle(string line){
    object seq=null;
    try{
      Dictionary<string,object> q;
      lock(sync){q=json.Deserialize<Dictionary<string,object>>(line);}
      q.TryGetValue("seq",out seq);
      var result=Exec(q);
      Write(new{seq=seq,ok=true,result=result});
    }catch(Exception ex){Write(new{seq=seq,ok=false,error=ex.GetBaseException().Message,exception=ex.ToString()});}
  }
  static void Read(){
    try{
      string line;while((line=Console.ReadLine())!=null){
        string request=line;
        root.BeginInvoke((Action)(()=>Handle(request)));
      }
      if(hidden&&!root.IsDisposed)root.BeginInvoke((Action)Shutdown);
    }catch(InvalidOperationException){}catch(IOException){}
  }
  [STAThread] public static int Main(string[] args){
    Console.InputEncoding=new UTF8Encoding(false);Console.OutputEncoding=new UTF8Encoding(false);
    output=Console.Out;Console.SetOut(TextWriter.Null);
    hidden=args.Contains("--hidden");readOnly=true;
    try{
      Directory.SetCurrentDirectory(AppDomain.CurrentDomain.BaseDirectory);
      var tmp=Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"AgentTemp");
      Directory.CreateDirectory(tmp);
      Environment.SetEnvironmentVariable("TEMP",tmp);
      Environment.SetEnvironmentVariable("TMP",tmp);
      Application.SetCompatibleTextRenderingDefault(false);
      Application.SetUnhandledExceptionMode(UnhandledExceptionMode.CatchException);
      Application.ThreadException+=(s,e)=>ReportLine(e.Exception.ToString());
      Report.Log+=ReportLine;
      root=new MDIParent(false);
      if(hidden){root.ShowInTaskbar=false;root.WindowState=FormWindowState.Minimized;}
      root.Shown+=(s,e)=>{
        if(hidden)root.Hide();
        Write(new{ok=true,ready=true,schema="openkk.sb3agent.ui.v1",pid=Process.GetCurrentProcess().Id});
        var t=new Thread(Read){IsBackground=true};t.Start();
      };
      Application.Run(root);return 0;
    }catch(Exception ex){Write(new{ok=false,ready=false,error=ex.ToString()});return 1;}
  }
}}
