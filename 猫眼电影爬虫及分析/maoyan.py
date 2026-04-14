import requests
from lxml import etree
import csv
import time
import os
import logging
from typing import List, Dict, Optional

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('maoyan_crawler.log', encoding='utf-8'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# 配置项
class Config:
    BASE_URL = 'https://maoyan.com/board/4'
    OUTPUT_FILE = 'maoyan1.csv'
    REQUEST_TIMEOUT = 15
    RETRY_TIMES = 3
    RETRY_DELAY = 2
    REQUEST_DELAY = 1.5
    MAX_PAGES = 10
    
    HEADERS = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
        'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
        'Accept-Encoding': 'gzip, deflate, br',
        'Connection': 'keep-alive',
        'Referer': 'https://maoyan.com/',
    }

class MaoyanCrawler:
    def __init__(self, config: Config):
        self.config = config
        self.session = requests.Session()
        self.session.headers.update(config.HEADERS)
        self.scraped_movies = set()
        
    def request_with_retry(self, url: str) -> Optional[requests.Response]:
        for attempt in range(self.config.RETRY_TIMES):
            try:
                response = self.session.get(
                    url, 
                    timeout=self.config.REQUEST_TIMEOUT
                )
                response.raise_for_status()
                return response
            except requests.RequestException as e:
                logger.warning(f"请求失败 (尝试 {attempt + 1}/{self.config.RETRY_TIMES}): {url}, 错误: {e}")
                if attempt < self.config.RETRY_TIMES - 1:
                    time.sleep(self.config.RETRY_DELAY)
                else:
                    logger.error(f"请求最终失败: {url}")
                    return None
    
    def parse_movie_list(self, url: str) -> List[Dict]:
        movies = []
        response = self.request_with_retry(url)
        if not response:
            return movies
            
        html = etree.HTML(response.text)
        infos = html.xpath('//dl[@class="board-wrapper"]/dd')
        
        if not infos:
            logger.warning(f"未找到电影信息，可能页面结构已改变: {url}")
            return movies
        
        for info in infos:
            try:
                movie = {
                    'title': self.safe_xpath(info, 'div/div/div[1]/p[1]/a/text()'),
                    'author': self.clean_text(self.safe_xpath(info, 'div/div/div[1]/p[2]/text()'), '主演：'),
                    'pub_time': self.clean_text(self.safe_xpath(info, 'div/div/div[1]/p[3]/text()'), '上映时间：'),
                    'star': self.parse_rating(info),
                    'detail_url': self.parse_detail_url(info)
                }
                
                if movie['title'] and movie['title'] not in self.scraped_movies:
                    movies.append(movie)
                    self.scraped_movies.add(movie['title'])
                    
            except Exception as e:
                logger.error(f"解析电影信息失败: {e}")
                continue
                
        return movies
    
    def safe_xpath(self, element, xpath: str) -> str:
        result = element.xpath(xpath)
        return result[0].strip() if result else ""
    
    def clean_text(self, text: str, prefix: str = "") -> str:
        return text.strip().strip(prefix).strip() if text else ""
    
    def parse_rating(self, info) -> str:
        star_1 = self.safe_xpath(info, 'div/div/div[2]/p/i[1]/text()')
        star_2 = self.safe_xpath(info, 'div/div/div[2]/p/i[2]/text()')
        return f"{star_1}{star_2}" if star_1 and star_2 else "0.0"
    
    def parse_detail_url(self, info) -> str:
        href = self.safe_xpath(info, 'div/div/div[1]/p[1]/a/@href')
        return f"https://maoyan.com{href}" if href else ""
    
    def get_movie_details(self, movie: Dict) -> Dict:
        if not movie.get('detail_url'):
            movie.update({'style': '未知', 'long_time': '未知'})
            return movie
            
        response = self.request_with_retry(movie['detail_url'])
        if not response:
            movie.update({'style': '未知', 'long_time': '未知'})
            return movie
            
        html = etree.HTML(response.text)
        
        style = self.safe_xpath(html, '/html/body/div[3]/div/div[2]/div[1]/ul/li[1]/text()')
        movie['style'] = style if style else '未知'
        
        long_time_text = self.safe_xpath(html, '/html/body/div[3]/div/div[2]/div[1]/ul/li[2]/text()')
        movie['long_time'] = self.parse_duration(long_time_text)
        
        return movie
    
    def parse_duration(self, text: str) -> str:
        if not text:
            return '未知'
        
        if '/' in text:
            parts = text.split('/')
            if len(parts) > 1:
                return parts[1].strip().strip('分钟')
        
        return text.strip().strip('分钟') or '未知'
    
    def validate_movie_data(self, movie: Dict) -> bool:
        if not movie.get('title'):
            return False
        if not movie.get('star') or movie['star'] == '0.0':
            logger.warning(f"电影评分缺失: {movie.get('title')}")
        return True
    
    def save_to_csv(self, movies: List[Dict], writer: csv.writer):
        for movie in movies:
            if self.validate_movie_data(movie):
                writer.writerow([
                    movie['title'],
                    movie['author'],
                    movie['pub_time'],
                    movie['star'],
                    movie['style'],
                    movie['long_time']
                ])
                logger.info(f"保存电影: {movie['title']}")
    
    def run(self):
        current_dir = os.path.dirname(__file__)
        csv_path = os.path.join(current_dir, self.config.OUTPUT_FILE)
        
        logger.info(f"开始爬取猫眼电影Top100...")
        logger.info(f"数据将保存到: {csv_path}")
        
        with open(csv_path, 'w', newline='', encoding='utf-8') as fp:
            writer = csv.writer(fp)
            writer.writerow(['title', 'author', 'pub_time', 'star', 'style', 'long_time'])
            
            urls = [
                f"{self.config.BASE_URL}?offset={i}" 
                for i in range(0, self.config.MAX_PAGES * 10, 10)
            ]
            
            total_movies = 0
            for page_num, url in enumerate(urls, 1):
                logger.info(f"正在爬取第 {page_num}/{self.config.MAX_PAGES} 页...")
                
                movies = self.parse_movie_list(url)
                
                for movie in movies:
                    movie = self.get_movie_details(movie)
                    logger.info(
                        f"电影: {movie['title']}, "
                        f"主演: {movie['author']}, "
                        f"上映: {movie['pub_time']}, "
                        f"评分: {movie['star']}, "
                        f"类型: {movie['style']}, "
                        f"时长: {movie['long_time']}分钟"
                    )
                
                self.save_to_csv(movies, writer)
                total_movies += len(movies)
                
                time.sleep(self.config.REQUEST_DELAY)
        
        logger.info(f"爬取完成! 共爬取 {total_movies} 部电影")
        logger.info(f"数据已保存到: {csv_path}")

def main():
    config = Config()
    crawler = MaoyanCrawler(config)
    crawler.run()

if __name__ == '__main__':
    main()
