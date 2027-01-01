// SPDX-License-Identifier: GPL-3.0-or-later
using System;
using System.IO;
using System.Drawing;
using System.Diagnostics;
using System.Reflection;
using System.Text;
using System.IO.Compression;
using System.Windows.Forms;
using System.Threading;
using System.Threading.Tasks;
using System.Runtime.InteropServices;
using System.Text.RegularExpressions;
[assembly:AssemblyTitle("ProEV • UFI003")]
[assembly:AssemblyVersion("2.3.0.0")]
class Wizard:Form {
    static Color navy=Color.FromArgb(21,37,56), blue=Color.FromArgb(25,84,185), muted=Color.FromArgb(78,98,120), bg=Color.FromArgb(241,245,251);
    Panel flash,profile,sim;
    Button first,second,third,go,check;
    TextBox user,pass,plmn,ssid,root,wifi;
    ComboBox apn,ip,network,auth;
    CheckBox agree,clean,roam;
    Label state;
    ProgressBar bar;
    bool busy=false; int page;
    string dir,backup=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"ProEV","UFI003");
    [DllImport("kernel32.dll")]static extern uint SetThreadExecutionState(uint flags);
    static Font Face(float size,bool bold=false){return new Font("Segoe UI",size,bold?FontStyle.Bold:FontStyle.Regular,GraphicsUnit.Point);}
    static T Box<T>(Control c,int x,int y,int w,int h) where T:Control,new(){
        T t=new T();t.SetBounds(x,y,w,h);c.Controls.Add(t);return t;
    }
    static Label Txt(Control c,string text,int x,int y,int w,int h,float size,Color color,bool bold=false){
        var t=Box<Label>(c,x,y,w,h);t.Font=Face(size,bold);t.ForeColor=color;t.Text=text;t.TextAlign=ContentAlignment.MiddleLeft;return t;
    }
    static Button Btn(Control c,string text,int x,int y,int w,int h,Action action){
        var b=Box<Button>(c,x,y,w,h);b.Text=text;b.FlatStyle=FlatStyle.Flat;b.FlatAppearance.BorderSize=0;b.Cursor=Cursors.Hand;b.Font=Face(10,true);
        b.BackColor=blue;b.ForeColor=Color.White;b.Click+=(s,e)=>action();return b;
    }
    static TextBox Field(Control c,string title,int x,int y,bool secret){
        Txt(c,title,x,y,355,25,10,navy,true);
        var t=Box<TextBox>(c,x,y+29,341,32);t.Font=Face(12);t.UseSystemPasswordChar=secret;return t;
    }
    static CheckBox Tick(Control c,string text,int x,int y,int w){
        var t=Box<CheckBox>(c,x,y,w,34);t.Text=text;t.ForeColor=navy;t.Font=Face(10);return t;
    }
    void Step(int n,int y,string title,string hint){
        Txt(flash,"0"+n,24,y,48,32,14,blue,true);
        Txt(flash,title,77,y,646,30,11,navy,true);
        Txt(flash,hint,77,y+31,650,44,10,muted);
    }
    static ComboBox List(Control c,string title,int x,int y,params string[] items){
        Txt(c,title,x,y,345,24,10,navy,true);
        var t=Box<ComboBox>(c,x,y+29,341,32);t.Font=Face(11);
        t.DropDownStyle=ComboBoxStyle.DropDownList;t.Items.AddRange(items);t.SelectedIndex=0;
        return t;
    }
    Wizard(){
        Text="ProEV   /   Мастер прошивки UFI003";Font=Face(10);BackColor=bg;
        AutoScaleMode=AutoScaleMode.None;ClientSize=new Size(810,684);FormBorderStyle=FormBorderStyle.FixedSingle;MaximizeBox=false;StartPosition=FormStartPosition.CenterScreen;
        var band=Box<Panel>(this,0,0,810,86);band.BackColor=navy;
        Txt(band,"ProEV    /    UFI003",26,6,400,44,20,Color.White,true);
        Txt(band,"UFI003_MB_V02     •     MSM8916     •     eMMC 4 / 8 ГБ",29,48,530,27,10,Color.LightSteelBlue);
        Txt(band,"OpenWrt  25.12.6-r9",581,15,215,30,12,Color.White,true);
        Txt(band,"Тестовая версия  2.3",582,45,210,25,10,Color.LightSteelBlue);
        first=Btn(this,"1    Оператор",26,103,179,42,()=>Page(0));
        second=Btn(this,"2    Доступ",211,103,179,42,()=>Page(1));
        third=Btn(this,"3    Прошивка",396,103,179,42,()=>Page(2));
        var help=Btn(this,"Инструкция",620,103,163,42,HelpText);help.BackColor=navy;
        sim=Box<Panel>(this,26,157,757,327);
        flash=Box<Panel>(this,26,157,757,327);profile=Box<Panel>(this,26,157,757,327);
        sim.BackColor=flash.BackColor=profile.BackColor=Color.White;
        apn=List(sim,"APN • выберите или введите свой",24,10,"internet","internet.yota","internet.mts.ru","internet.beeline.ru","internet.tele2.ru");
        apn.DropDownStyle=ComboBoxStyle.DropDown;apn.SelectedIndex=-1;
        ip=List(sim,"Тип IP",390,10,"IPv4","IPv4 + IPv6","IPv6");
        network=List(sim,"Режим сети",24,79,"Автоматически","Только 4G","Только 3G","Только 2G");
        auth=List(sim,"Авторизация оператора",390,79,"Без авторизации","PAP","CHAP","PAP или CHAP");
        user=Field(sim,"Логин оператора",24,148,false);
        pass=Field(sim,"Пароль оператора",390,148,true);
        user.Enabled=pass.Enabled=false;
        auth.SelectedIndexChanged+=(s,e)=>{user.Enabled=pass.Enabled=auth.SelectedIndex>0;};
        plmn=Field(sim,"PLMN • пустое поле для автовыбора",24,216,false);
        roam=Tick(sim,"Разрешить передачу данных в роуминге",390,241,358);
        Txt(sim,"Уточните APN и авторизацию у оператора. Используйте SIM без запроса PIN-кода.",24,282,710,34,10,muted);
        ssid=Field(profile,"Имя сети Wi-Fi",24,16,false);ssid.Text="ProEV";
        root=Field(profile,"Пароль администратора root",390,16,true);
        wifi=Field(profile,"Пароль Wi-Fi",24,88,true);
        var show=Tick(profile,"Показать оба пароля",390,113,332);
        show.CheckedChanged+=(s,e)=>{foreach(var t in new[]{root,wifi})t.UseSystemPasswordChar=!show.Checked;};
        Txt(profile,"Разные пароли по 12–63 символа. Латиница, цифры и знаки без пробелов. Сохраните их перед прошивкой. Адрес управления после установки — 192.168.8.1.",24,156,710,52,10,muted);
        clean=Tick(profile,"Удалить VPN, WOL, уведомления об обновлениях и пакеты Bluetooth",24,216,710);clean.Checked=true;
        Txt(profile,"Профиль ProEV  •  USB ECM, русский LuCI, TTL 64, watchdog и запуск служб. Профиль SIM и доступ сохраняются в прошивке даже после сброса.",24,258,712,58,10,navy,true);
        Step(1,10,"Проверьте маркировку UFI003_MB_V02","Только заводская ОС, 4 или 8 ГБ. Закройте программы управления Android, отключите другие устройства ADB и 9008. Нужно 10 ГБ на диске.");
        Step(2,94,"Подключите модем кабелем данных","Мастер проверит драйверы, USB ADB и порт 9008. Если Windows запросит права для установки драйвера, подтвердите запрос.");
        Step(3,178,"Дождитесь проверки резервной копии","Подтвердите замену заводской ОС после проверки. Не отключайте питание. После записи мастер отправит команду перезагрузки.");
        agree=Tick(flash,"Я проверил модель платы и могу повторно войти в EDL для восстановления.",25,277,710);
        state=Txt(this,"Подготовка встроенных компонентов…",27,492,755,66,10,navy,true);
        bar=Box<ProgressBar>(this,27,560,755,8);bar.Style=ProgressBarStyle.Continuous;
        check=Btn(this,"Проверить комплект",26,590,225,48,()=>{if(page==0)Run("test");else Page(page-1);});check.BackColor=navy;
        go=Btn(this,"Далее",465,590,318,48,Next);
        var link=Box<LinkLabel>(this,27,648,750,27);link.Text="Открыть папку резервных копий";link.LinkColor=blue;
        link.LinkClicked+=(s,e)=>{if(Directory.Exists(backup))Process.Start("explorer.exe","\""+backup+"\"");else MessageBox.Show("Резервных копий пока нет.");};
        Page(0);
        FormClosing+=(s,e)=>{if(busy){e.Cancel=true;MessageBox.Show("Дождитесь окончания операции. Не отключайте модем.");}};
        Shown+=async(s,e)=>{Busy(true);try{dir=await Task.Run(()=>Extract());Busy(false);state.Text="Для загрузки нужен интернет. Права на Firehose и MBN не подтверждены. Используйте только при наличии права на эти файлы. Подробности — в инструкции.";}catch(Exception ex){state.Text=ex.Message;busy=false;}};
    }
    void HelpText(){
        MessageBox.Show(this,"Загрузка с Google, GitHub и OpenWrt при проверке или прошивке. Права на Firehose и MBN не подтверждены. Убедитесь в праве использования и ознакомьтесь с условиями SDK на developer.android.com/studio/terms.\n\n1. Укажите настройки SIM своего тарифа. Установите разные пароли Wi-Fi и root. Данные оператора сохранятся в образе на модеме и после сброса. Не передавайте устройство с личным профилем.\n\n2. Подключите только UFI003_MB_V02 с заводской ОС. Мастер установит доступные драйверы. Для Windows Update и резервной загрузки из каталога Microsoft нужен независимый интернет. При наличии штатной ссылки мастер попробует включить ADB через USB-сеть. Иначе нужен штатный доступ либо аппаратный EDL.\n\n3. После полной копии подтвердите замену ОС. При сбое записи оставьте модем в EDL и обратитесь к специалисту. Автоматического отката нет.\n\n4. После 18 проверок дождитесь обычной загрузки. Интернет и USB проверьте на магнитоле. Первая загрузка может занять несколько минут.\n\nEDL Client © B. Kerler, GPLv3. ADB • Android Platform Tools.","Инструкция ProEV");
    }
    void Page(int n){
        page=n;sim.Visible=n==0;profile.Visible=n==1;flash.Visible=n==2;
        Button[] tabs={first,second,third};
        for(int i=0;i<3;i++){tabs[i].BackColor=i==n?blue:Color.White;tabs[i].ForeColor=i==n?Color.White:blue;}
        check.Text=n==0?"Проверить комплект":"Назад";
        go.Text=n==0?"Далее    /    Доступ":n==1?"Далее    /    Прошивка":"Найти модем и прошить";
    }
    void Next(){
        if(!Regex.IsMatch(apn.Text.Trim(),@"^[a-zA-Z0-9][a-zA-Z0-9.-]{0,62}$") ||
           !Regex.IsMatch(plmn.Text.Trim(),@"^([0-9]{5,6})?$") ||
           (auth.SelectedIndex>0 && (user.Text.Length==0 || pass.Text.Length==0))){
            Page(0);MessageBox.Show("Укажите APN и параметры авторизации. PLMN — 5 или 6 цифр, либо оставьте поле пустым.");return;}
        if(page==0){Page(1);return;}
        if(!Regex.IsMatch(ssid.Text,"^[a-zA-Z0-9_-]{1,32}$") || root.Text==wifi.Text ||
           !Regex.IsMatch(root.Text,"^[!-~]{12,63}$") || !Regex.IsMatch(wifi.Text,"^[!-~]{12,63}$")){
            Page(1);MessageBox.Show("Укажите имя Wi-Fi латиницей без пробелов и два разных пароля длиной 12–63 символа.");return;}
        if(page==1){Page(2);return;}
        Run("flash");
    }
    void Busy(bool on){
        busy=on;foreach(Control c in new Control[]{go,check,first,second,third,sim,profile,flash})c.Enabled=!on;
        SetThreadExecutionState(on?0x80000001u:0x80000000u);
    }
    static string Extract(){
        string path=Path.Combine(Path.GetTempPath(),"ProEV-"+Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(path);
        using(var s=Assembly.GetExecutingAssembly().GetManifestResourceStream("bundle"))
        using(var z=new ZipArchive(s,ZipArchiveMode.Read)) z.ExtractToDirectory(path);
        return path;
    }
    static int Backend(string path,string action,string[] input,Func<string,bool> line){
        var si=new ProcessStartInfo(Path.Combine(path,"python.exe"),"-B -X utf8 -u backend.py "+action);
        si.UseShellExecute=false;si.CreateNoWindow=true;si.WorkingDirectory=path;
        si.RedirectStandardInput=si.RedirectStandardOutput=si.RedirectStandardError=true;
        si.StandardOutputEncoding=si.StandardErrorEncoding=new UTF8Encoding(false);
        using(var p=Process.Start(si)){
            p.ErrorDataReceived+=(s,e)=>{};p.BeginErrorReadLine();
            using(var writer=new StreamWriter(p.StandardInput.BaseStream,new UTF8Encoding(false),1024,true)){
                writer.AutoFlush=true;
                foreach(string value in input)writer.WriteLine(value);
                string msg;
                while((msg=p.StandardOutput.ReadLine())!=null){
                    if(msg==":USB"){writer.WriteLine(DriverSupport.Inspect());continue;}
                    if(msg.StartsWith(":INSTALL|")){writer.WriteLine(DriverSupport.Repair(msg.Substring(1)));continue;}
                    bool answer=line(msg);
                    if(msg.StartsWith("?"))writer.WriteLine(answer?"YES":"NO");
                }
                p.WaitForExit();return p.ExitCode;
            }
        }
    }
    bool Line(string msg){
        if(msg.StartsWith("?"))return MessageBox.Show(this,msg.Substring(1),"Подтверждение",MessageBoxButtons.YesNo,MessageBoxIcon.Warning,MessageBoxDefaultButton.Button2)==DialogResult.Yes;
        if(msg.StartsWith("@")){
            var a=msg.Substring(1).Split('|');bar.Value=int.Parse(a[0]);state.Text=a[1];
        }
        if(msg.StartsWith("!")){state.ForeColor=Color.Firebrick;state.Text=msg.Substring(1);}
        if(msg.StartsWith("#"))backup=msg.Substring(1);
        return false;
    }
    async void Run(string mode){
        if(busy)return;
        if(mode=="flash" && !agree.Checked){MessageBox.Show("Сначала подтвердите маркировку и доступ к EDL.");return;}
        string[] values=mode=="flash"?new[]{apn.Text.Trim(),new[]{"ipv4","ipv4v6","ipv6"}[ip.SelectedIndex],
            new[]{"any","4g","3g","2g"}[network.SelectedIndex],new[]{"none","pap","chap","pap|chap"}[auth.SelectedIndex],
            user.Text,pass.Text,plmn.Text.Trim(),roam.Checked?"1":"0",ssid.Text,wifi.Text,root.Text,clean.Checked?"1":"0"}:new string[0];
        foreach(var value in values)if(value.Contains("\n")||value.Contains("\r"))return;
        Busy(true);state.Text="Подготовка…";state.ForeColor=navy;bar.Value=0;
        try{
            int rc=await Task.Run(()=>Backend(dir,mode,values,msg=>(bool)Invoke(new Func<string,bool>(Line),msg)));
            if(rc!=0 && state.ForeColor!=Color.Firebrick)Line("!Операция прервана. Если запись началась, не отключайте модем.");
            if(rc==0 && mode=="flash"){agree.Checked=false;root.Clear();wifi.Clear();pass.Clear();}
        }catch(Exception ex){Line("!"+ex.Message);}
        finally{Busy(false);}
    }
    static void Clear(string path){
        if(path!=null && Directory.Exists(path) && Path.GetDirectoryName(Path.GetFullPath(path)).TrimEnd('\\')==Path.GetTempPath().TrimEnd('\\') && Regex.IsMatch(Path.GetFileName(path),"^ProEV-[a-f0-9]{32}$")){
            try{Directory.Delete(path,true);}catch(IOException){}catch(UnauthorizedAccessException){}
        }
    }
    [STAThread] static int Main(string[] args){
        if(args.Length==3 && args[0]=="--driver"){
            try{return DriverSupport.Install(args[1],args[2]);}catch{return 26;}
        }
        if(args.Length==1 && args[0]=="--check-catalog"){
            try{return Catalog.Run("EDL",@"USB\VID_05C6&PID_9008",()=>false,true);}catch{return 26;}
        }
        Application.EnableVisualStyles();Application.SetCompatibleTextRenderingDefault(false);
        if(args.Length==1 && (args[0]=="--self-test" || args[0]=="--check-downloads")){
            if(!DriverSupport.Test())return 20;
            string path=Extract();
            try{return Backend(path,args[0]=="--self-test"?"offline":"diagnostics",new string[0],s=>false);}finally{Clear(path);}
        }
        using(var mutex=new Mutex(true,"Local\\ProEV-UFI003-r9",out created)){
            if(!created){MessageBox.Show("Мастер уже запущен.");return 1;}
            using(var w=new Wizard()){try{Application.Run(w);}finally{Clear(w.dir);}}
        }
        return 0;
    }
    static bool created;
}
