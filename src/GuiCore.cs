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
  static readonly JavaScriptSerializer json=new JavaScriptSerializer{MaxJsonLength=134217728,RecursionLimit=40};
  static readonly object sync=new object();
  static readonly Queue<string> log=new Queue<string>();
  static TextWriter output;
  static MDIParent root;


  static long serial;
  sealed class Token { public long id; }
  static readonly ConditionalWeakTable<object,Token> tokens=new ConditionalWeakTable<object,Token>();
  static long Id(object c){return tokens.GetValue(c,x=>new Token{id=++serial}).id;}
  static void Write(object response){lock(sync){output.WriteLine(json.Serialize(response));output.Flush();}}
  static void ReportLine(string msg){lock(sync){if(log.Count>=500)log.Dequeue();log.Enqueue(msg);}}
  static string Get(Dictionary<string,object> q,string key,string fallback=null){
    object value;
    if(q.TryGetValue(key,out value)&&value!=null)return Convert.ToString(value,CultureInfo.InvariantCulture);
    if(fallback!=null)return fallback;
    throw new ArgumentException("Missing "+key);
  }
  static bool Bool(Dictionary<string,object> q,string key,bool fallback=false){return bool.Parse(Get(q,key,fallback.ToString()));}
  static int Int(Dictionary<string,object> q,string key,int fallback=-1){return int.Parse(Get(q,key,fallback.ToString()),CultureInfo.InvariantCulture);}
  sealed class Entry {
    public long id,parent,window;
    public string name,type,text;
    public bool enabled,visible;
    public int count=-1;
    public object value;
    [ScriptIgnore] public object target;
  }
  static string Short(string s){return s==null||s.Length<321?s:s.Substring(0,320);}
  static void Item(ToolStripItem item,long pid,long window,List<Entry> rows,HashSet<object> seen){
    if(!seen.Add(item)||item.IsDisposed)return;
    var menu=item as ToolStripMenuItem;
    rows.Add(new Entry{id=Id(item),parent=pid,window=window,target=item,name=item.Name,type=item.GetType().Name,text=Short(item.Text),
      enabled=item.Enabled,visible=item.Visible,value=menu==null?null:(object)menu.Checked});
    var sub=item as ToolStripDropDownItem;
    if(sub!=null&&sub.HasDropDownItems)foreach(ToolStripItem x in sub.DropDownItems)Item(x,Id(item),window,rows,seen);
    var host=item as ToolStripControlHost;
    if(host!=null)Visit(host.Control,Id(item),window,rows,seen);
  }
  static void Visit(Control c,long pid,long window,List<Entry> rows,HashSet<object> seen){
    if(c==null||c.IsDisposed||!seen.Add(c))return;
    long id=Id(c);
    if(c is Form)window=id;
    var e=new Entry{id=id,parent=pid,window=window,name=c.Name,type=c.GetType().Name,text=Short(c.Text),enabled=c.Enabled,visible=c.Visible,target=c};
    if(c is CheckBox)e.value=((CheckBox)c).Checked;
    else if(c is RadioButton)e.value=((RadioButton)c).Checked;
    else if(c is NumericUpDown)e.value=((NumericUpDown)c).Value;
    else if(c is ListView){var v=(ListView)c;e.count=v.Items.Count;e.value=v.SelectedIndices.Cast<int>().Take(100).ToArray();}
    else if(c is TreeView){var v=(TreeView)c;e.count=v.Nodes.Count;e.value=v.SelectedNode==null?null:v.SelectedNode.FullPath;}
    else if(c is ComboBox){var v=(ComboBox)c;e.count=v.Items.Count;e.value=v.SelectedIndex;}
    else if(c is ListBox){var v=(ListBox)c;e.count=v.Items.Count;e.value=v.SelectedIndex;}
    else if(c is TabControl){var v=(TabControl)c;e.count=v.TabCount;e.value=v.SelectedIndex;}
    else if(c is DataGridView){var v=(DataGridView)c;e.count=v.RowCount;e.value=v.ColumnCount;}
    rows.Add(e);
    if(c is ToolStrip)foreach(ToolStripItem x in ((ToolStrip)c).Items)Item(x,id,window,rows,seen);
    if(c.ContextMenuStrip!=null)Visit(c.ContextMenuStrip,id,window,rows,seen);
    foreach(Control child in c.Controls)Visit(child,id,window,rows,seen);
  }
  static List<Entry> Walk(){
    var rows=new List<Entry>();var seen=new HashSet<object>();
    foreach(Form form in Application.OpenForms.Cast<Form>().ToArray())Visit(form,0,0,rows,seen);
    return rows;
  }
  static Entry Find(Dictionary<string,object> q){
    long id=Int(q,"control");var name=Get(q,"name","");long window=Int(q,"window");
    var all=Walk().Where(x=>(window<0||x.window==window)&&(id>0?x.id==id:name!=""&&x.name==name)).ToArray();
    if(all.Length!=1)throw new ArgumentException("Expected a unique control; found "+all.Length+". Use snapshot and control ID.");
    return all[0];
  }
  static TreeNode Node(TreeView t,string path){
    var nodes=t.Nodes;TreeNode n=null;
    foreach(string part in path.Split(new[]{'/'},StringSplitOptions.RemoveEmptyEntries)){
      n=nodes[int.Parse(part,CultureInfo.InvariantCulture)];nodes=n.Nodes;
    }
    return n;
  }
  static object Items(object c,Dictionary<string,object> q){
    int first=Math.Max(0,Int(q,"first",0)),limit=Math.Min(1000,Math.Max(1,Int(q,"limit",100)));
    var result=new List<object>();int count=0;
    if(c is TreeView){
      var t=(TreeView)c;var node=Node(t,Get(q,"path",""));var a=node==null?t.Nodes:node.Nodes;
      count=a.Count;for(int i=first;i<count&&result.Count<limit;i++)result.Add(new{index=i,text=a[i].Text,children=a[i].Nodes.Count});
    }else if(c is ListView){
      var a=((ListView)c).Items;count=a.Count;
      for(int i=first;i<count&&result.Count<limit;i++)result.Add(new{index=i,cells=a[i].SubItems.Cast<ListViewItem.ListViewSubItem>().Select(x=>x.Text).ToArray(),selected=a[i].Selected});
    }else if(c is DataGridView){
      var a=((DataGridView)c).Rows;count=a.Count;
      for(int i=first;i<count&&result.Count<limit;i++)result.Add(new{index=i,cells=a[i].Cells.Cast<DataGridViewCell>().Select(x=>Convert.ToString(x.Value)).ToArray()});
    }else{
      IList a=c is ComboBox?(IList)((ComboBox)c).Items:c is ListBox?(IList)((ListBox)c).Items:null;
      if(a==null)throw new ArgumentException("items expects a tree, list, combo box or grid");
      count=a.Count;for(int i=first;i<count&&result.Count<limit;i++)result.Add(new{index=i,text=Convert.ToString(a[i])});
    }
    return new{total=count,rows=result};
  }
  static bool closing;
  static Form[] Documents(){
    return root.DockContents.Values.SelectMany(list=>list).Cast<Form>().Where(f=>!f.IsDisposed).ToArray();
  }
  static bool Dirty(Form f){
    var content=f as EditedContent;
    return content!=null&&content.Changed;
  }
  static void Shutdown(){
    if(closing||root.IsDisposed)return;
    var docs=Documents();
    if(docs.Any(Dirty)){Write(new{ok=false,eventName="closeBlocked",error="Edited documents remain"});return;}
    closing=true;
    foreach(Form doc in docs){
      if(!doc.IsDisposed)doc.Close();
      if(!doc.IsDisposed){closing=false;Write(new{ok=false,eventName="closeBlocked",error=doc.Text});return;}
    }
    // Hidden dock windows can stay registered after their Dispose. The upstream shutdown loop expects this list to shrink.
    foreach(var pair in root.DockContents)pair.Value.RemoveAll(x=>x.IsDisposed);
    root.Close();
  }

}}
